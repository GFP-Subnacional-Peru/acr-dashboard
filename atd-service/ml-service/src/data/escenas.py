"""Escenas Sentinel-2 L2A desde catálogos STAC públicos.

Planetary Computer firma las URL con un token SAS anónimo. Earth Search (Element84)
sirve los mismos productos como COG públicos en AWS y es el catálogo que ya usa el
visor Java (SentinelCatalogo), así que sus identificadores coinciden con el par T1/T2
que el especialista ve en pantalla.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import pyproj
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT

FUENTES = {
    "pc": "https://planetarycomputer.microsoft.com/api/stac/v1",
    "es": "https://earth-search.aws.element84.com/v1",
}
COLECCION = "sentinel-2-l2a"
BANDAS = ["B02", "B03", "B04", "B08", "B11", "B12"]
BANDAS_10M = {"B02", "B03", "B04", "B08"}
ALIAS_ES = {"B02": "blue", "B03": "green", "B04": "red", "B08": "nir",
            "B11": "swir16", "B12": "swir22", "SCL": "scl"}

GDAL_HTTP = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff",
    "GDAL_HTTP_MULTIRANGE": "YES",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "2",
    "GDAL_HTTP_TIMEOUT": "60",
    "VSI_CACHE": "TRUE",
}


def zona_utm(lon: float, lat: float) -> str:
    zona = int((lon + 180) // 6) + 1
    return f"EPSG:{(32700 if lat < 0 else 32600) + zona}"


@dataclass(frozen=True)
class Rejilla:
    """Rejilla de trabajo: todo raster del motor se lee remuestreado a esta malla."""

    crs: str
    transform: Affine
    ancho: int
    alto: int

    @property
    def res(self) -> float:
        return abs(self.transform.a)

    @property
    def limites(self) -> tuple[float, float, float, float]:
        x0, y1 = self.transform.c, self.transform.f
        return x0, y1 - self.alto * self.res, x0 + self.ancho * self.res, y1

    @classmethod
    def desde_bbox(cls, bbox, crs: str = "EPSG:32718", res: float = 10.0) -> "Rejilla":
        t = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        xmin, ymin, xmax, ymax = t.transform_bounds(*bbox, densify_pts=21)
        xmin, ymin = math.floor(xmin / res) * res, math.floor(ymin / res) * res
        xmax, ymax = math.ceil(xmax / res) * res, math.ceil(ymax / res) * res
        return cls(crs, Affine(res, 0, xmin, 0, -res, ymax),
                   int(round((xmax - xmin) / res)), int(round((ymax - ymin) / res)))

    @classmethod
    def centrada(cls, lon: float, lat: float, lado_px: int, res: float = 10.0,
                 crs: str | None = None) -> "Rejilla":
        crs = crs or zona_utm(lon, lat)
        x, y = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)
        medio = lado_px * res / 2
        x0 = math.floor((x - medio) / res) * res
        y1 = math.ceil((y + medio) / res) * res
        return cls(crs, Affine(res, 0, x0, 0, -res, y1), lado_px, lado_px)

    def bbox_4326(self) -> tuple[float, float, float, float]:
        t = pyproj.Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True)
        return t.transform_bounds(*self.limites, densify_pts=21)

    def perfil(self, bandas: int, dtype: str, nodata=None) -> dict:
        p = {"driver": "GTiff", "crs": self.crs, "transform": self.transform,
             "width": self.ancho, "height": self.alto, "count": bandas, "dtype": dtype,
             "compress": "deflate", "tiled": True, "blockxsize": 512, "blockysize": 512,
             "BIGTIFF": "IF_SAFER"}
        if nodata is not None:
            p["nodata"] = nodata
        if dtype in ("uint16", "int16", "uint8"):
            p["predictor"] = 2
        return p


def catalogo(fuente: str):
    from pystac_client import Client

    if fuente == "pc":
        import planetary_computer

        return Client.open(FUENTES["pc"], modifier=planetary_computer.sign_inplace)
    return Client.open(FUENTES["es"])


def buscar(fuente: str, bbox, desde: str, hasta: str, nubes_max: float = 60,
           limite: int = 300) -> list:
    busqueda = catalogo(fuente).search(
        collections=[COLECCION], bbox=list(bbox), datetime=f"{desde}/{hasta}",
        query={"eo:cloud_cover": {"lt": nubes_max}}, max_items=limite)
    items = list(busqueda.items())
    return sorted(items, key=lambda i: i.properties.get("eo:cloud_cover", 100.0))


def item_por_id(item_id: str, fuente: str = "es"):
    items = list(catalogo(fuente).search(collections=[COLECCION], ids=[item_id]).items())
    if not items:
        raise LookupError(f"La escena {item_id} no está en el catálogo {fuente}")
    return items[0]


def fecha(item) -> dt.date:
    return item.datetime.date() if item.datetime else dt.date.fromisoformat(
        item.properties["datetime"][:10])


def baldosa(item) -> str:
    p = item.properties
    if p.get("s2:mgrs_tile"):
        return p["s2:mgrs_tile"]
    if p.get("grid:code"):
        return p["grid:code"].replace("MGRS-", "")
    m = re.search(r"_T?(\d{2}[A-Z]{3})_", item.id)
    return m.group(1) if m else item.id


def agrupar_por_fecha(items) -> dict[dt.date, list]:
    """Un mismo paso del satélite puede cubrir la caja con dos baldosas MGRS; los
    reprocesos repiten baldosa y fecha, y me quedo con el primero (el menos nuboso)."""
    grupos: dict[dt.date, dict[str, object]] = {}
    for it in items:
        grupos.setdefault(fecha(it), {}).setdefault(baldosa(it), it)
    return {f: list(b.values()) for f, b in sorted(grupos.items())}


def clave(item, banda: str) -> str:
    if banda in item.assets:
        return banda
    alias = ALIAS_ES.get(banda)
    if alias and alias in item.assets:
        return alias
    raise KeyError(f"{item.id} no trae la banda {banda}")


def escala_offset(item, banda: str) -> tuple[float, float]:
    """Reflectancia = DN·escala + offset.

    Desde la línea base de procesamiento 04.00 (25-01-2022) ESA suma 1000 a los DN
    (BOA_ADD_OFFSET = -1000). Earth Search ya lo restó en sus COG y lo marca con
    earthsearch:boa_offset_applied, pero su raster:bands sigue declarando offset -0.1:
    en la misma escena DN_PC - DN_ES = 1000 exactos. Por eso esa marca va primero."""
    if item.properties.get("earthsearch:boa_offset_applied") is True:
        return 1e-4, 0.0
    activo = item.assets[clave(item, banda)]
    rb = activo.extra_fields.get("raster:bands") or []
    if rb and "scale" in rb[0]:
        return float(rb[0]["scale"]), float(rb[0].get("offset", 0.0))
    try:
        base = float(item.properties.get("s2:processing_baseline", "0"))
    except ValueError:
        base = 0.0
    return 1e-4, (-0.1 if base >= 4.0 else 0.0)


def leer_activo(href: str, rejilla: Rejilla, remuestreo: Resampling, nodata: float = 0) -> np.ndarray:
    with rasterio.Env(**GDAL_HTTP):
        with rasterio.open(href) as src:
            with WarpedVRT(src, crs=rejilla.crs, transform=rejilla.transform,
                           width=rejilla.ancho, height=rejilla.alto, resampling=remuestreo,
                           src_nodata=nodata, nodata=nodata) as vrt:
                return vrt.read(1)


def firmar(item, fuente: str):
    if fuente == "pc":
        import planetary_computer

        return planetary_computer.sign(item)
    return item


def leer_escena(item, rejilla: Rejilla, fuente: str, bandas=BANDAS) -> tuple[np.ndarray, np.ndarray]:
    """Devuelve (reflectancia [len(bandas), H, W] float32 con NaN sin dato, SCL uint8)."""
    item = firmar(item, fuente)

    def una(banda: str) -> np.ndarray:
        nativa = 10.0 if banda in BANDAS_10M else 20.0
        rs = Resampling.nearest if nativa == rejilla.res else Resampling.bilinear
        dn = leer_activo(item.assets[clave(item, banda)].href, rejilla, rs).astype("float32")
        esc, off = escala_offset(item, banda)
        return np.where(dn > 0, np.clip(dn * esc + off, 0.0, None), np.nan).astype("float32")

    with ThreadPoolExecutor(max_workers=len(bandas) + 1) as pool:
        futuras = [pool.submit(una, b) for b in bandas]
        f_scl = pool.submit(leer_activo, item.assets[clave(item, "SCL")].href, rejilla,
                            Resampling.nearest)
        refl = np.stack([f.result() for f in futuras])
        scl = f_scl.result().astype("uint8")
    return refl, scl


def leer_fecha(items, rejilla: Rejilla, fuente: str) -> tuple[np.ndarray, np.ndarray]:
    """Mosaico de las baldosas de una misma fecha: el primer dato válido manda."""
    refl, scl = None, None
    for it in items:
        r, s = leer_escena(it, rejilla, fuente)
        if refl is None:
            refl, scl = r, s
            continue
        vacio = np.isnan(refl[0]) & ~np.isnan(r[0])
        refl[:, vacio] = r[:, vacio]
        scl[vacio] = s[vacio]
    return refl, scl
