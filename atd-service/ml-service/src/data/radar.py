"""Sentinel-1 RTC (Planetary Computer): el radar ve a través de las nubes.

La pérdida de dosel baja la retrodispersión VH, que en bosque viene sobre todo del
volumen de copas (Reiche et al. 2021 construyen RADD sobre VV y VH). Para cada polígono
mido el cambio en dB y le resto el mismo cambio en un anillo alrededor, que absorbe la
humedad del suelo y la estación:

    Δσ = 10·log₁₀(med VH_T2 / med VH_T1)|polígono − 10·log₁₀(med VH_T2 / med VH_T1)|anillo

Δσ ≤ −1 dB respalda la pérdida. Es evidencia de apoyo, no una alerta por sí misma.
"""
from __future__ import annotations

import numpy as np
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from scipy import ndimage
from shapely.geometry import mapping

from src.data import escenas

COLECCION_S1 = "sentinel-1-rtc"


def mediana_vh(rejilla: escenas.Rejilla, desde: str, hasta: str, max_escenas: int = 6) -> tuple[np.ndarray | None, int]:
    cat = escenas.catalogo("pc")
    items = list(cat.search(collections=[COLECCION_S1], bbox=list(rejilla.bbox_4326()),
                            datetime=f"{desde}/{hasta}", max_items=max_escenas * 3).items())
    capas = []
    for it in items[:max_escenas]:
        if "vh" not in it.assets:
            continue
        it = escenas.firmar(it, "pc")
        a = escenas.leer_activo(it.assets["vh"].href, rejilla, Resampling.bilinear, nodata=0).astype("float32")
        capas.append(np.where(a > 0, a, np.nan))
    if not capas:
        return None, 0
    with np.errstate(all="ignore"):
        return np.nanmedian(np.stack(capas), axis=0), len(capas)


def anomalia(g_utm, rejilla: escenas.Rejilla, t1: tuple[str, str], t2: tuple[str, str]) -> dict:
    vh1, n1 = mediana_vh(rejilla, *t1)
    vh2, n2 = mediana_vh(rejilla, *t2)
    if vh1 is None or vh2 is None:
        return {"s1_escenas_t1": n1, "s1_escenas_t2": n2, "s1_anomalia_db": None}
    poli = geometry_mask([mapping(g_utm)], out_shape=(rejilla.alto, rejilla.ancho),
                         transform=rejilla.transform, invert=True)
    d = ndimage.distance_transform_edt(~poli) * rejilla.res
    anillo = (d > 50) & (d <= 300)
    with np.errstate(all="ignore"):
        delta = 10 * np.log10(vh2 / vh1)
    dentro = float(np.nanmedian(delta[poli])) if poli.any() else np.nan
    ref = float(np.nanmedian(delta[anillo])) if anillo.any() else 0.0
    an = dentro - ref
    return {"s1_escenas_t1": n1, "s1_escenas_t2": n2,
            "s1_anomalia_db": None if not np.isfinite(an) else round(an, 2),
            "s1_respalda": bool(np.isfinite(an) and an <= -1.0)}
