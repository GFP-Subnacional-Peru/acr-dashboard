"""Detección independiente: candidatas propias dentro de un ACR, sin esperar a GeoBosques.

Parto el área en bloques de 1024 × 1024 píxeles (10 km), armo en memoria la mediana
limpia de T1 y de T2 con las fechas que más ven el bloque, paso la red por las dos y
me quedo con la transición bosque → suelo o minería (generate_alerts.mapa_cambio).
Cada polígono sale con origen IA_PROPIA y, si se pide, con la anomalía VH de Sentinel-1.
Un polígono partido por el borde de dos bloques sale como dos candidatas.
"""
from __future__ import annotations

import datetime as dt
import math
import warnings
from typing import Callable

import numpy as np
import pyproj
from affine import Affine
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from shapely.geometry import box, mapping, shape
from shapely.ops import transform as transformar

from src.data import escenas, radar
from src.inference import poligonos as pol
from src.inference.generate_alerts import alertas, mapa_cambio
from src.preprocessing.cloud_and_indices import apilar, mascara_valida

BLOQUE = 1024


def bloques(g_utm, res: float, crs: str) -> list[escenas.Rejilla]:
    xmin, ymin, xmax, ymax = g_utm.bounds
    lado = BLOQUE * res
    x0, y1 = math.floor(xmin / res) * res, math.ceil(ymax / res) * res
    out = []
    for j in range(math.ceil((y1 - ymin) / lado)):
        for i in range(math.ceil((xmax - x0) / lado)):
            bx, by = x0 + i * lado, y1 - j * lado
            if g_utm.intersects(box(bx, by - lado, bx + lado, by)):
                out.append(escenas.Rejilla(crs, Affine(res, 0, bx, 0, -res, by), BLOQUE, BLOQUE))
    return out


def compuesto(rejilla: escenas.Rejilla, desde: str, hasta: str, cfg: dict, max_fechas: int,
              fuente: str = "es") -> tuple[np.ndarray | None, list[str]]:
    items = escenas.buscar(fuente, rejilla.bbox_4326(), desde, hasta, cfg["catalogo"]["nubes_max_escena"])
    grupos = escenas.agrupar_por_fecha(items)
    gruesa = escenas.Rejilla(rejilla.crs, Affine(60.0, 0, rejilla.transform.c, 0, -60.0, rejilla.transform.f),
                             math.ceil(rejilla.ancho * rejilla.res / 60), math.ceil(rejilla.alto * rejilla.res / 60))
    invalidas = cfg["nubes"]["scl_invalidas"]
    ranking = []
    for f, its in grupos.items():
        scl = np.zeros((gruesa.alto, gruesa.ancho), "uint8")
        for it in its:
            it = escenas.firmar(it, fuente)
            s = escenas.leer_activo(it.assets[escenas.clave(it, "SCL")].href, gruesa, Resampling.nearest)
            scl = np.where(scl == 0, s, scl)
        ranking.append((float(mascara_valida(scl, invalidas, 0).mean()), f, its))
    ranking.sort(key=lambda t: -t[0])
    elegidas = [t for t in ranking if t[0] >= 0.15][:max_fechas]
    if not elegidas:
        return None, []
    capas = []
    for _, _, its in elegidas:
        refl, scl = escenas.leer_fecha(its, rejilla, fuente)
        ok = mascara_valida(scl, invalidas, cfg["nubes"]["dilatacion_px"]) & np.isfinite(refl[0])
        capas.append(np.where(ok[None], refl, np.nan))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        mediana = np.nanmedian(np.stack(capas), axis=0)
    return apilar(mediana, cfg["indices"]), [str(t[1]) for t in elegidas]


def detectar(geom84, t1: tuple[str, str], t2: tuple[str, str], cfg: dict, segmentador,
             usar_s1: bool = False, max_fechas: int = 4, avance: Callable[[float, str], None] | None = None) -> dict:
    c = geom84.representative_point()
    crs = escenas.zona_utm(c.x, c.y)
    g_utm = transformar(pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform, geom84)
    res = float(cfg["aoi"]["resolucion_m"])
    lista = bloques(g_utm, res, crs)
    feats, resumen = [], []
    for k, rej in enumerate(lista, start=1):
        if avance:
            avance((k - 1) / len(lista), f"bloque {k}/{len(lista)}")
        pila1, fechas1 = compuesto(rej, *t1, cfg, max_fechas)
        pila2, fechas2 = compuesto(rej, *t2, cfg, max_fechas)
        if pila1 is None or pila2 is None:
            resumen.append({"bloque": k, "estado": "sin fechas limpias"})
            continue
        p1, v1 = segmentador.probabilidades(pila1)
        p2, v2 = segmentador.probabilidades(pila2)
        dentro = geometry_mask([mapping(g_utm)], out_shape=(rej.alto, rej.ancho), transform=rej.transform, invert=True)
        clase, pc = mapa_cambio(p1, p2, v1 & dentro, v2 & dentro, cfg)
        meta = {"t1": f"{t1[0]}/{t1[1]}", "t2": f"{t2[0]}/{t2[1]}", "fechas_t1": fechas1, "fechas_t2": fechas2,
                "modelo": segmentador.descripcion}
        nuevas = alertas(clase, pc, None, rej, cfg["inferencia"]["mmu_ha"], meta, prefijo=f"IA-B{k:02d}")
        if usar_s1:
            for f in nuevas:
                g = transformar(pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform,
                                shape(f["geometry"]))
                f["properties"].update(radar.anomalia(g, rej, t1, t2))
        feats.extend(nuevas)
        resumen.append({"bloque": k, "estado": "ok", "candidatas": len(nuevas), "fechas_t1": fechas1,
                        "fechas_t2": fechas2})
    if avance:
        avance(1.0, "listo")
    for i, f in enumerate(feats, start=1):
        f["properties"]["id"] = f"IA-{dt.date.today():%Y%m%d}-{i:04d}"
    return {"type": "FeatureCollection", "features": feats, "bloques": resumen,
            "area_ha": round(pol.area_ha(geom84), 1), "origen": "IA_PROPIA"}
