"""Etiquetas débiles por reglas espectrales y de cambio, y corte en parches de 256×256.

    python -m src.data.weak_labels

Clases: 0 bosque/vegetación, 1 agua/ríos, 2 deforestación/suelo desnudo, 3 minería
aluvial/dragas, 255 sin etiqueta (la pérdida no la cuenta).

Reglas de una fecha:
  agua    MNDWI ≥ a  y  NDVI ≤ b
  bosque  NDVI ≥ c   y  MNDWI ≤ e
  suelo   NDVI ≤ f   y  BSI ≥ g  y  MNDWI ≤ h  y no agua
  minería pozas pequeñas (no conectadas al río) a menos de D m del cauce con relave
          desnudo alrededor, el relave junto a esas pozas, y agua del río con turbidez
          anómala respecto de su propia mediana (las dragas levantan sedimento en un
          río de aguas negras como el Nanay).
Regla de cambio en T2: bosque cerrado en T1 (NDVI ≥ 0,70) con ΔNDVI y ΔNBR ≤ −0,25 pasa a
suelo; si además el índice fluvial Φ supera phi_max, queda sin etiqueta para no enseñarle
a la red que una playa es deforestación.

Si existe data/labels/etiquetas.geojson (dibujado en QGIS, campo «clase» 0-3 y campo
opcional «periodo» T1/T2/ambos), sus polígonos mandan sobre las reglas.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import rasterize
from scipy import ndimage

from src import config
from src.data import escenas
from src.preprocessing import fluvial as fluv
from src.preprocessing.cloud_and_indices import ORDEN, normalizar

IGNORAR = 255


def disco(r: int) -> np.ndarray:
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def turbidez_anomala(rojo: np.ndarray, rio: np.ndarray, z_min: float, rojo_min: float) -> np.ndarray:
    """z robusto del rojo en el agua del río: z = (ρ − mediana)/(1,4826·MAD)."""
    vals = rojo[rio & np.isfinite(rojo)]
    if vals.size < 500:
        return np.zeros_like(rio)
    med = np.median(vals)
    mad = 1.4826 * np.median(np.abs(vals - med)) + 1e-4
    with np.errstate(invalid="ignore"):
        return rio & ((rojo - med) / mad >= z_min) & (rojo >= rojo_min)


def reglas_fecha(pila: np.ndarray, nombres: list[str], cfg: dict, res: float) -> dict:
    r = cfg["etiquetas_debiles"]
    c = {n: pila[i] for i, n in enumerate(nombres)}
    valido = np.all(np.isfinite(pila), axis=0)
    ndvi, mndwi, bsi = c["NDVI"], c["MNDWI"], c["BSI"]
    with np.errstate(invalid="ignore"):
        agua = valido & (mndwi >= r["agua"]["mndwi_min"]) & (ndvi <= r["agua"]["ndvi_max"])
        bosque = valido & (ndvi >= r["bosque"]["ndvi_min"]) & (mndwi <= r["bosque"]["mndwi_max"])
        suelo = (valido & (ndvi <= r["suelo"]["ndvi_max"]) & (bsi >= r["suelo"]["bsi_min"])
                 & (mndwi <= r["suelo"]["mndwi_max"]) & ~agua)

    m = r["mineria"]
    px_ha = 1e4 / res ** 2
    comp, _ = ndimage.label(agua, structure=np.ones((3, 3), bool))
    area = np.bincount(comp.ravel())
    area[0] = 0
    rio = (area >= m["rio_area_min_ha"] * px_ha)[comp]
    poza = ((area > 0) & (area <= m["poza_area_max_ha"] * px_ha))[comp]
    dist_rio = (ndimage.distance_transform_edt(~rio) * res) if rio.any() else np.full(agua.shape, np.inf)
    cerca = dist_rio <= m["distancia_rio_max_m"]
    with np.errstate(invalid="ignore"):
        relave = suelo & (bsi >= m["relave_bsi_min"])
    k = disco(max(1, round(m["relave_radio_m"] / res)))
    semilla = poza & cerca & ndimage.binary_dilation(relave, structure=k)
    ids = np.unique(comp[semilla])
    poza_minera = np.isin(comp, ids[ids > 0])
    relave_minero = relave & cerca & ndimage.binary_dilation(poza_minera, structure=k)
    turbia = turbidez_anomala(c["B04"], rio, m.get("turbidez_z_min", 6.0), m.get("turbidez_rojo_min", 0.04))
    mineria = poza_minera | relave_minero | turbia

    etiqueta = np.full(agua.shape, IGNORAR, "uint8")
    etiqueta[bosque] = 0
    etiqueta[agua] = 1
    etiqueta[suelo] = 2
    etiqueta[mineria] = 3
    etiqueta[~valido] = IGNORAR
    return {"etiqueta": etiqueta, "agua": agua, "rio": rio, "mineria": mineria, "turbia": turbia,
            "valido": valido, "dist_rio": dist_rio}


def regla_cambio(t1: np.ndarray, t2: np.ndarray, nombres: list[str], e2: dict, phi: np.ndarray,
                 cfg: dict) -> np.ndarray:
    r = cfg["etiquetas_debiles"]
    i_ndvi, i_nbr = nombres.index("NDVI"), nombres.index("NBR")
    with np.errstate(invalid="ignore"):
        perdida = ((t1[i_ndvi] >= r["cambio"]["ndvi_t1_min"])
                   & (t2[i_ndvi] - t1[i_ndvi] <= r["cambio"]["d_ndvi_max"])
                   & (t2[i_nbr] - t1[i_nbr] <= r["cambio"]["d_nbr_max"])
                   & e2["valido"] & ~e2["agua"] & ~e2["mineria"])
    etiqueta = e2["etiqueta"].copy()
    fluvial = phi > r["fluvial"]["phi_max"]
    etiqueta[perdida & ~fluvial] = 2
    etiqueta[perdida & fluvial] = IGNORAR
    return etiqueta


def etiquetas_reales(ruta: Path, rejilla: escenas.Rejilla, periodo: str) -> np.ndarray | None:
    if not ruta.exists():
        return None
    import geopandas as gpd

    gdf = gpd.read_file(ruta).to_crs(rejilla.crs)
    if "periodo" in gdf.columns:
        gdf = gdf[gdf["periodo"].fillna("ambos").isin([periodo, "ambos"])]
    if gdf.empty:
        return None
    formas = [(g, int(c)) for g, c in zip(gdf.geometry, gdf["clase"]) if g is not None]
    return rasterize(formas, out_shape=(rejilla.alto, rejilla.ancho), transform=rejilla.transform,
                     fill=IGNORAR, dtype="uint8")


def bloques_validacion(alto: int, ancho: int, lado: int, frac: float, semilla: int) -> np.ndarray:
    """Validación por bloques espaciales: la autocorrelación hace trampa si mezclo píxeles
    vecinos entre entrenamiento y validación (Roberts et al. 2017)."""
    rng = np.random.default_rng(semilla)
    nb_y, nb_x = -(-alto // lado), -(-ancho // lado)
    n_val = max(1, round(frac * nb_y * nb_x))
    val = np.zeros((nb_y, nb_x), bool)
    val.flat[rng.choice(nb_y * nb_x, n_val, replace=False)] = True
    return val


def cortar(z: np.ndarray, etiqueta: np.ndarray, valido: np.ndarray, prefijo: str, cfg: dict,
           val_bloques: np.ndarray, lado_bloque: int, destino: Path) -> dict:
    p = cfg["parches"]
    lado, paso = p["lado"], p["lado"] - p["solape"]
    alto, ancho = etiqueta.shape
    cuenta = {"train": np.zeros(4, np.int64), "val": np.zeros(4, np.int64)}
    n = {"train": 0, "val": 0}
    for y0 in range(0, max(alto - lado, 0) + 1, paso):
        for x0 in range(0, max(ancho - lado, 0) + 1, paso):
            v = valido[y0:y0 + lado, x0:x0 + lado]
            e = etiqueta[y0:y0 + lado, x0:x0 + lado]
            if v.mean() < p["min_validos"] or (e != IGNORAR).mean() < 0.30:
                continue
            by = slice(y0 // lado_bloque, (y0 + lado - 1) // lado_bloque + 1)
            bx = slice(x0 // lado_bloque, (x0 + lado - 1) // lado_bloque + 1)
            toca = val_bloques[by, bx]
            if toca.all():
                split = "val"
            elif not toca.any():
                split = "train"
            else:
                continue
            np.savez_compressed(destino / split / f"{prefijo}_{y0:05d}_{x0:05d}.npz",
                                x=z[:, y0:y0 + lado, x0:x0 + lado].astype("float16"), y=e)
            cuenta[split] += np.bincount(e[e != IGNORAR].ravel(), minlength=4)[:4]
            n[split] += 1
    return {s: {"parches": n[s], "pixeles_por_clase": cuenta[s].tolist()} for s in n}


def leer_pila(ruta: Path) -> tuple[np.ndarray, escenas.Rejilla, dict]:
    with rasterio.open(ruta) as src:
        rej = escenas.Rejilla(src.crs.to_string(), src.transform, src.width, src.height)
        return src.read().astype("float32"), rej, src.profile.copy()


def principal() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    cfg = config.cargar(args.config)
    nombres = config.nombres_canales(cfg)
    assert nombres[:6] == list(ORDEN)
    stats = json.loads(config.ruta("data/processed/estadisticas.json").read_text(encoding="utf-8"))

    t1, rej, perfil = leer_pila(config.ruta("data/processed/T1_compuesto.tif"))
    t2, _, _ = leer_pila(config.ruta("data/processed/T2_compuesto.tif"))
    e1 = reglas_fecha(t1, nombres, cfg, rej.res)
    e2 = reglas_fecha(t2, nombres, cfg, rej.res)

    ruta_fluv = config.ruta("data/processed/fluvial.tif")
    if ruta_fluv.exists():
        with rasterio.open(ruta_fluv) as src:
            phi = src.read(3)
    else:
        phi = fluv.calcular(rej, cfg, [e1["agua"], e2["agua"]])["phi"]
    etiquetas = {"T1": e1["etiqueta"], "T2": regla_cambio(t1, t2, nombres, e2, phi, cfg)}

    reales = config.ruta(cfg["etiquetas_debiles"]["etiquetas_reales"])
    for periodo in etiquetas:
        manual = etiquetas_reales(reales, rej, periodo)
        if manual is not None:
            etiquetas[periodo] = np.where(manual != IGNORAR, manual, etiquetas[periodo])
            print(f"{periodo}: {int((manual != IGNORAR).sum())} píxeles etiquetados a mano")

    perfil.update(count=1, dtype="uint8", nodata=IGNORAR, predictor=2)
    for periodo, e in etiquetas.items():
        with rasterio.open(config.ruta(f"data/labels/{periodo}_debil.tif"), "w", **perfil) as dst:
            dst.write(e, 1)

    destino = config.carpeta("data/tiles")
    for split in ("train", "val"):
        d = config.carpeta(destino / split)
        for viejo in d.glob("*.npz"):
            viejo.unlink()
    lado_bloque = 4 * cfg["parches"]["lado"]
    val = bloques_validacion(rej.alto, rej.ancho, lado_bloque, cfg["parches"]["validacion"], cfg["semilla"])
    resumen = {"clases": cfg["clases"], "bloque_validacion_px": lado_bloque, "periodos": {}}
    for periodo, pila in (("T1", t1), ("T2", t2)):
        z, valido = normalizar(pila, stats)
        resumen["periodos"][periodo] = cortar(z, etiquetas[periodo], valido, periodo, cfg, val,
                                              lado_bloque, destino)
        e = etiquetas[periodo]
        frac = np.bincount(e[e != IGNORAR].ravel(), minlength=4)[:4] / max((e != IGNORAR).sum(), 1)
        print(f"{periodo}: etiquetado {(e != IGNORAR).mean():.1%} · bosque {frac[0]:.1%} agua {frac[1]:.1%} "
              f"suelo {frac[2]:.2%} minería {frac[3]:.3%} · turbidez anómala {int(e2['turbia'].sum()) if periodo == 'T2' else int(e1['turbia'].sum())} px")
        print(f"   parches {resumen['periodos'][periodo]}")
    (destino / "resumen.json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
