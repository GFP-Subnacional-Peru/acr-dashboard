"""Máscara de nubes con SCL, índices espectrales, compuesto de mediana y normalización.

    python -m src.preprocessing.cloud_and_indices --periodo T1 T2

Lee data/raw/<periodo>/*.tif (salida de download_sentinel) y escribe en data/processed/
el compuesto de 11 canales (6 bandas + 5 índices), el conteo de observaciones limpias por
píxel y las estadísticas de normalización compartidas por T1 y T2.
"""
from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window
from scipy import ndimage

from src import config

EPS = 1e-6
CLASES_NUBE = {3, 8, 9, 10}
ORDEN = ("B02", "B03", "B04", "B08", "B11", "B12")


def mascara_valida(scl: np.ndarray, invalidas=(0, 1, 3, 8, 9, 10), dilatacion: int = 3) -> np.ndarray:
    """True donde el píxel sirve. Solo dilato nubes y sombras, no el borde sin dato."""
    invalida = np.isin(scl, list(invalidas))
    nube = [c for c in invalidas if c in CLASES_NUBE]
    if dilatacion > 0 and nube:
        invalida |= ndimage.binary_dilation(np.isin(scl, nube), structure=np.ones((3, 3), bool),
                                            iterations=dilatacion)
    return ~invalida


def _nd(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return ((a - b) / (a + b + EPS)).astype("float32")


def indices(refl: np.ndarray, orden=ORDEN) -> dict[str, np.ndarray]:
    b = {k: refl[i] for i, k in enumerate(orden)}
    with np.errstate(divide="ignore", invalid="ignore"):
        bsi = ((b["B11"] + b["B04"]) - (b["B08"] + b["B02"])) / (
            (b["B11"] + b["B04"]) + (b["B08"] + b["B02"]) + EPS)
    return {
        "NDVI": _nd(b["B08"], b["B04"]),
        "NDWI": _nd(b["B03"], b["B08"]),
        "MNDWI": _nd(b["B03"], b["B11"]),
        "NBR": _nd(b["B08"], b["B12"]),
        "BSI": bsi.astype("float32"),
    }


def ndti(refl: np.ndarray, orden=ORDEN) -> np.ndarray:
    """Turbidez (Lacaux et al. 2007): sube con el sedimento en suspensión."""
    return _nd(refl[orden.index("B04")], refl[orden.index("B03")])


def apilar(refl: np.ndarray, nombres_indices, orden=ORDEN) -> np.ndarray:
    ind = indices(refl, orden)
    return np.concatenate([refl, np.stack([ind[n] for n in nombres_indices])]).astype("float32")


def normalizar(pila: np.ndarray, stats: dict) -> tuple[np.ndarray, np.ndarray]:
    """z = (x - μ)/σ recortado a [-5, 5]; sin dato pasa a 0. Devuelve (z, válido)."""
    mu = np.asarray(stats["media"], "float32")[:, None, None]
    sd = np.asarray(stats["desv"], "float32")[:, None, None]
    valido = np.all(np.isfinite(pila), axis=0)
    z = np.clip((pila - mu) / sd, -5, 5)
    return np.where(np.isfinite(z), z, 0).astype("float32"), valido


def compuesto(rutas: list[Path], salida: Path, salida_obs: Path, nombres_indices,
              invalidas, dilatacion: int, filas: int = 512) -> dict:
    """Mediana por píxel de las fechas limpias. La mediana es robusta a nubes que la SCL
    no marcó: con n fechas tolera hasta ⌈n/2⌉-1 contaminadas sin moverse."""
    with rasterio.open(rutas[0]) as ref:
        perfil = ref.profile.copy()
        alto, ancho = ref.height, ref.width
    mascaras = []
    for r in rutas:
        with rasterio.open(r) as src:
            mascaras.append(mascara_valida(src.read(7), invalidas, dilatacion))
    obs = np.sum(mascaras, axis=0).astype("uint8")

    perfil.update(count=6 + len(nombres_indices), dtype="float32", nodata=np.nan, predictor=3)
    with rasterio.open(salida, "w", **perfil) as dst:
        for i, nombre in enumerate(list(ORDEN) + list(nombres_indices), start=1):
            dst.set_band_description(i, nombre)
        for y0 in range(0, alto, filas):
            h = min(filas, alto - y0)
            ventana = Window(0, y0, ancho, h)
            capas = []
            for r, m in zip(rutas, mascaras):
                with rasterio.open(r) as src:
                    dn = src.read(list(range(1, 7)), window=ventana).astype("float32")
                ok = m[y0:y0 + h] & (dn[0] > 0)
                capas.append(np.where(ok[None], dn / 10000.0, np.nan))
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                mediana = np.nanmedian(np.stack(capas), axis=0)
            dst.write(apilar(mediana, nombres_indices), window=ventana)

    perfil_obs = {k: v for k, v in perfil.items() if k not in ("predictor",)}
    perfil_obs.update(count=1, dtype="uint8", nodata=None, predictor=2)
    with rasterio.open(salida_obs, "w", **perfil_obs) as dst:
        dst.write(obs, 1)
    return {"fechas": [r.stem for r in rutas], "pixeles": int(alto * ancho),
            "sin_observacion": float((obs == 0).mean()), "observaciones_media": float(obs.mean())}


def estadisticas(rutas: list[Path], nombres: list[str], diezmado: int = 4) -> dict:
    muestras = []
    for r in rutas:
        with rasterio.open(r) as src:
            a = src.read(out_shape=(src.count, src.height // diezmado, src.width // diezmado))
        a = a.reshape(a.shape[0], -1)
        muestras.append(a[:, np.all(np.isfinite(a), axis=0)])
    a = np.concatenate(muestras, axis=1)
    return {"canales": nombres, "media": a.mean(axis=1).round(6).tolist(),
            "desv": np.maximum(a.std(axis=1), 1e-4).round(6).tolist(), "pixeles": int(a.shape[1])}


def principal() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--periodo", nargs="+", default=["T1", "T2"])
    args = ap.parse_args()
    cfg = config.cargar(args.config)
    nombres_ind = cfg["indices"]
    salidas = []
    for periodo in args.periodo:
        rutas = sorted(config.carpeta(f"data/raw/{periodo}").glob("*.tif"))
        if not rutas:
            raise SystemExit(f"No hay escenas en data/raw/{periodo}: corre antes download_sentinel")
        salida = config.ruta(f"data/processed/{periodo}_compuesto.tif")
        res = compuesto(rutas, salida, config.ruta(f"data/processed/{periodo}_observaciones.tif"),
                        nombres_ind, cfg["nubes"]["scl_invalidas"], cfg["nubes"]["dilatacion_px"])
        print(f"{periodo}: {len(rutas)} fechas · sin observación limpia {res['sin_observacion']:.1%} "
              f"· observaciones por píxel {res['observaciones_media']:.2f}")
        salidas.append(salida)
    todos = [config.ruta(f"data/processed/{p}_compuesto.tif") for p in ("T1", "T2")]
    todos = [p for p in todos if p.exists()]
    stats = estadisticas(todos, config.nombres_canales(cfg))
    config.ruta("data/processed/estadisticas.json").write_text(
        json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Estadísticas de normalización:", ", ".join(
        f"{n} μ={m:.3f} σ={s:.3f}" for n, m, s in zip(stats["canales"], stats["media"], stats["desv"])))


if __name__ == "__main__":
    principal()
