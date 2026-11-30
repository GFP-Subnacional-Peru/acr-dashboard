"""Índice de dinámica fluvial Φ: qué tan probable es que un cambio sea obra del río.

    Φ(x) = 1 − [1 − 4·o(x)·(1 − o(x))] · [1 − exp(−d(x)/λ)]

o(x) es la ocurrencia de agua 1984-2021 (JRC Global Surface Water, Pekel et al. 2016) en
[0, 1] y d(x) la distancia en metros al agua permanente (o ≥ 0,9). El término 4o(1−o) es
la varianza de Bernoulli normalizada: vale 1 donde el agua va y viene (o = 0,5) y 0 donde
siempre hubo o nunca hubo agua. exp(−d/λ) decae con la distancia al cauce. Φ es el «o»
probabilístico de las dos señales, 1 − (1 − S)(1 − P): basta una para que el píxel sea
fluvialmente dinámico (aguajal estacional, playa, barrial, orilla que se come el río).

    python -m src.preprocessing.fluvial
"""
from __future__ import annotations

import argparse

import numpy as np
import rasterio
from rasterio.enums import Resampling
from scipy import ndimage

from src import config
from src.data import escenas


def ocurrencia_jrc(rejilla: escenas.Rejilla) -> np.ndarray | None:
    """Ocurrencia de agua JRC GSW remuestreada a la rejilla; None si el catálogo no responde."""
    try:
        cat = escenas.catalogo("pc")
        items = list(cat.search(collections=["jrc-gsw"], bbox=list(rejilla.bbox_4326())).items())
    except Exception as e:  # noqa: BLE001 - sin JRC el índice cae a la versión local
        print(f"  JRC GSW no disponible ({e.__class__.__name__}); uso agua local")
        return None
    o = np.full((rejilla.alto, rejilla.ancho), np.nan, "float32")
    for it in items:
        it = escenas.firmar(it, "pc")
        a = escenas.leer_activo(it.assets["occurrence"].href, rejilla, Resampling.bilinear,
                                nodata=255).astype("float32")
        ok = np.isnan(o) & (a <= 100)
        o[ok] = a[ok] / 100.0
    return o if np.isfinite(o).any() else None


def distancia_permanente(o: np.ndarray, umbral: float, res: float) -> np.ndarray:
    permanente = np.nan_to_num(o, nan=0.0) >= umbral
    if not permanente.any():
        return np.full(o.shape, np.inf, "float32")
    return (ndimage.distance_transform_edt(~permanente) * res).astype("float32")


def indice(o: np.ndarray, d: np.ndarray, lam: float) -> np.ndarray:
    o = np.clip(np.nan_to_num(o, nan=0.0), 0, 1)
    estacional = 4.0 * o * (1.0 - o)
    cercania = np.exp(-d / lam)
    return (1.0 - (1.0 - estacional) * (1.0 - cercania)).astype("float32")


def calcular(rejilla: escenas.Rejilla, cfg: dict, agua_local: list[np.ndarray] | None = None) -> dict:
    f = cfg["fluvial"]
    o = ocurrencia_jrc(rejilla) if f.get("usar_jrc_gsw", True) else None
    fuente = "JRC GSW 1984-2021"
    if o is None:
        if not agua_local:
            raise RuntimeError("Sin JRC GSW ni mapas de agua locales para estimar la ocurrencia")
        o = np.mean([a.astype("float32") for a in agua_local], axis=0)
        fuente = "agua local T1/T2"
    elif agua_local:
        hoy = np.mean([a.astype("float32") for a in agua_local], axis=0)
        o = np.where(np.isfinite(o), o, hoy)
    d = distancia_permanente(o, f["ocurrencia_permanente"], rejilla.res)
    return {"ocurrencia": o.astype("float32"), "distancia_m": d,
            "phi": indice(o, d, f["lambda_m"]), "fuente": fuente}


def principal() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    cfg = config.cargar(args.config)
    ref = config.ruta("data/processed/T2_compuesto.tif")
    with rasterio.open(ref) as src:
        rej = escenas.Rejilla(src.crs.to_string(), src.transform, src.width, src.height)
        perfil = src.profile.copy()
    r = calcular(rej, cfg)
    perfil.update(count=3, dtype="float32", nodata=np.nan, predictor=3)
    with rasterio.open(config.ruta("data/processed/fluvial.tif"), "w", **perfil) as dst:
        for i, k in enumerate(("ocurrencia", "distancia_m", "phi"), start=1):
            dst.write(np.where(np.isfinite(r[k]), r[k], np.float32(1e6) if k == "distancia_m" else np.nan), i)
            dst.set_band_description(i, k)
    phi = r["phi"]
    print(f"Φ ({r['fuente']}): media {np.nanmean(phi):.3f} · píxeles con Φ>0,6: {(phi > 0.6).mean():.1%}")


if __name__ == "__main__":
    principal()
