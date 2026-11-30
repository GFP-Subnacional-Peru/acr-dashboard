"""De máscara de cambio a polígonos con área geodésica y métricas de forma.

Área: la integro sobre el elipsoide WGS84 (pyproj.Geod), no en el plano UTM; en Loreto la
diferencia es chica, pero así el número es el mismo en cualquier zona.
Forma, en el plano UTM:
    ancho equivalente  w = 2A/P       (una franja de largo ℓ ≫ w tiene A ≈ ℓw, P ≈ 2ℓ)
    elongación         Λ = P²/(4πA)   (1 para un círculo; crece con trochas y orillas)
"""
from __future__ import annotations

import math

import numpy as np
import pyproj
import rasterio.features
from scipy import ndimage
from shapely.geometry import mapping, shape
from shapely.ops import transform as transformar, unary_union

GEOD = pyproj.Geod(ellps="WGS84")


def componentes(mascara: np.ndarray, min_px: int) -> tuple[np.ndarray, int]:
    lab, n = ndimage.label(mascara, structure=np.ones((3, 3), bool))
    if n == 0:
        return lab, 0
    tam = np.bincount(lab.ravel())
    tam[0] = 0
    vivos = tam >= min_px
    lab = np.where(vivos[lab], lab, 0)
    return lab.astype("int32"), int(vivos.sum())


def vectorizar(lab: np.ndarray, transform, crs: str) -> dict[int, object]:
    piezas: dict[int, list] = {}
    for geom, v in rasterio.features.shapes(lab, mask=lab > 0, transform=transform, connectivity=8):
        piezas.setdefault(int(v), []).append(shape(geom))
    return {k: unary_union(v).buffer(0) for k, v in piezas.items()}


def a_wgs84(geom, crs: str):
    t = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    return transformar(t.transform, geom)


def area_ha(geom_wgs84) -> float:
    a, _ = GEOD.geometry_area_perimeter(geom_wgs84)
    return abs(a) / 1e4


def forma(geom_plano) -> dict:
    a, p = geom_plano.area, geom_plano.length
    if a <= 0 or p <= 0:
        return {"ancho_equivalente_m": 0.0, "elongacion": 0.0}
    return {"ancho_equivalente_m": round(2 * a / p, 1), "elongacion": round(p * p / (4 * math.pi * a), 2)}


def utm_texto(lon: float, lat: float) -> str:
    zona = int((lon + 180) // 6) + 1
    epsg = (32700 if lat < 0 else 32600) + zona
    x, y = pyproj.Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True).transform(lon, lat)
    return f"{zona}{'S' if lat < 0 else 'N'} {x:.0f} E {y:.0f} N"


def geojson(geom_wgs84) -> dict:
    return mapping(geom_wgs84.simplify(0.00002, preserve_topology=True))
