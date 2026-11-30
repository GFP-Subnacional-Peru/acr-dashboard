"""Descarga Sentinel-2 L2A de T1 y T2 para la caja de Loreto.

    python -m src.data.download_sentinel --periodo T1 T2 [--fuente pc|es] [--max-fechas 6]

Por cada fecha guarda data/raw/<periodo>/<AAAA-MM-DD>.tif en la rejilla UTM de 10 m con
7 bandas: B02 B03 B04 B08 B11 B12 como reflectancia×10000 (uint16, 0 = sin dato) y la SCL.
B11 y B12 (20 m) se remuestrean bilineal a 10 m; la SCL, por vecino más cercano. Todo
píxel fuera del polígono geográfico de la caja queda sin dato.

Las fechas se eligen por la fracción limpia dentro de la caja (SCL leída a 60 m), no por
la nubosidad de la baldosa MGRS entera, que mide 110 km de lado.
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import rasterio
import shapely
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom
from shapely.geometry import box, mapping

from src import config
from src.data import escenas
from src.preprocessing.cloud_and_indices import mascara_valida


def mascara_caja(bbox, rejilla: escenas.Rejilla) -> np.ndarray:
    """True dentro del rectángulo geográfico (densificado: en UTM sus lados se curvan)."""
    caja = shapely.segmentize(box(*bbox), 0.002)
    geom = transform_geom("EPSG:4326", rejilla.crs, mapping(caja))
    return geometry_mask([geom], out_shape=(rejilla.alto, rejilla.ancho),
                         transform=rejilla.transform, invert=True)


def fraccion_limpia(items, rejilla: escenas.Rejilla, dentro: np.ndarray, fuente: str,
                    invalidas) -> float:
    scl = np.zeros((rejilla.alto, rejilla.ancho), "uint8")
    for it in items:
        it = escenas.firmar(it, fuente)
        s = escenas.leer_activo(it.assets[escenas.clave(it, "SCL")].href, rejilla,
                                Resampling.nearest)
        scl = np.where(scl == 0, s, scl)
    ok = mascara_valida(scl, invalidas, dilatacion=0) & dentro
    return float(ok.sum() / max(dentro.sum(), 1))


def guardar(ruta, refl: np.ndarray, scl: np.ndarray, rejilla: escenas.Rejilla, dentro: np.ndarray,
            nombres) -> None:
    dn = np.where(np.isfinite(refl), np.clip(np.round(refl * 10000), 1, 65535), 0).astype("uint16")
    dn[:, ~dentro] = 0
    scl = np.where(dentro, scl, 0).astype("uint16")
    with rasterio.open(ruta, "w", **rejilla.perfil(7, "uint16", nodata=0)) as dst:
        dst.write(dn, list(range(1, 7)))
        dst.write(scl, 7)
        for i, n in enumerate(list(nombres) + ["SCL"], start=1):
            dst.set_band_description(i, n)


def descargar_periodo(cfg: dict, periodo: str, fuente: str, max_fechas: int, rehacer: bool) -> list[dict]:
    aoi, cat = cfg["aoi"], cfg["catalogo"]
    rej = escenas.Rejilla.desde_bbox(aoi["bbox"], aoi["crs_trabajo"], aoi["resolucion_m"])
    rej60 = escenas.Rejilla.desde_bbox(aoi["bbox"], aoi["crs_trabajo"], 60.0)
    dentro, dentro60 = mascara_caja(aoi["bbox"], rej), mascara_caja(aoi["bbox"], rej60)
    invalidas = cfg["nubes"]["scl_invalidas"]
    p = cfg["periodos"][periodo]

    items = escenas.buscar(fuente, aoi["bbox"], p["desde"], p["hasta"], cat["nubes_max_escena"])
    grupos = escenas.agrupar_por_fecha(items)
    print(f"{periodo} {p['desde']}…{p['hasta']}: {len(items)} escenas en {len(grupos)} fechas (fuente {fuente})")
    candidatas = []
    for f, its in grupos.items():
        frac = fraccion_limpia(its, rej60, dentro60, fuente, invalidas)
        candidatas.append((frac, f, its))
        print(f"  {f}  baldosas={len(its)}  limpio en la caja={frac:.0%}")
    candidatas.sort(key=lambda c: -c[0])
    elegidas = [c for c in candidatas if c[0] >= 0.15][:max_fechas]

    carpeta = config.carpeta(f"data/raw/{periodo}")
    for viejo in carpeta.glob("*.tif"):
        if rehacer or viejo.stem not in {str(c[1]) for c in elegidas}:
            viejo.unlink()
    manifiesto = []
    for frac, f, its in sorted(elegidas, key=lambda c: c[1]):
        salida = carpeta / f"{f}.tif"
        registro = {"fecha": str(f), "fraccion_limpia": round(frac, 4),
                    "escenas": [i.id for i in its],
                    "nubes_baldosa": [i.properties.get("eo:cloud_cover") for i in its],
                    "linea_base": sorted({str(i.properties.get("s2:processing_baseline")) for i in its})}
        manifiesto.append(registro)
        if salida.exists():
            print(f"  ya está {salida.name}")
            continue
        t0 = time.time()
        refl, scl = escenas.leer_fecha(its, rej, fuente)
        guardar(salida, refl, scl, rej, dentro, escenas.BANDAS)
        print(f"  {salida.name}  {rej.ancho}×{rej.alto} px  {time.time() - t0:.0f} s")
    (carpeta / "escenas.json").write_text(json.dumps(
        {"periodo": periodo, "fuente": fuente, "bbox": aoi["bbox"], "crs": rej.crs,
         "fechas": manifiesto}, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifiesto


def principal() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--periodo", nargs="+", default=["T1", "T2"])
    ap.add_argument("--fuente", choices=["pc", "es"], default="pc")
    ap.add_argument("--max-fechas", type=int, default=None)
    ap.add_argument("--rehacer", action="store_true")
    args = ap.parse_args()
    cfg = config.cargar(args.config)
    n = args.max_fechas or cfg["catalogo"]["max_fechas_por_periodo"]
    for periodo in args.periodo:
        m = descargar_periodo(cfg, periodo, args.fuente, n, args.rehacer)
        if not m:
            raise SystemExit(f"{periodo}: ninguna fecha con al menos 15 % de la caja limpia")


if __name__ == "__main__":
    principal()
