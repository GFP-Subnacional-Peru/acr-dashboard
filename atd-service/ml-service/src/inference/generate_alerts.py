"""Alertas propias: bosque en T1 que en T2 es deforestación o minería.

    python -m src.inference.generate_alerts [--checkpoint models/checkpoints/mejor.pt]

    P_c(x) = p₁(bosque | x) · [p₂(suelo | x) + p₂(minería | x)]

Marco el píxel si p₁(bosque) ≥ τ₁ y P_c ≥ τ_c; la clase final es la mayor entre suelo y
minería en T2. Si las dos clasificaciones son independientes, P_c es la probabilidad de
la transición; con errores p₁ y p₂, el error del cambio crece como 1 − (1 − e₁)(1 − e₂),
por eso pido confianza alta en las dos fechas. Agrupo píxeles 8-conectados y descarto
manchas menores que la unidad mínima de mapeo (0,5 ha = 50 píxeles de 10 m).

Aparte marco «indicio de dragado»: agua en T1 que en T2 la red ve como minería (agua
turbia o relave en el cauce). No es pérdida de bosque; va al especialista como indicio.

Salidas: data/alerts/alertas_loreto.tif (banda 1 clase: 2 deforestación, 3 minería,
4 indicio de dragado; banda 2 P_c×100) y data/alerts/alertas_loreto.geojson.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json

import numpy as np
import rasterio

from src import config
from src.data import escenas
from src.inference import poligonos as pol
from src.inference.predictor import Segmentador

TIPOS = {2: "Deforestación", 3: "Minería aluvial", 4: "Indicio de dragado (agua turbia)"}


def mapa_cambio(p1: np.ndarray, p2: np.ndarray, v1: np.ndarray, v2: np.ndarray, cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    inf = cfg["inferencia"]
    ambos = v1 & v2
    pc = p1[0] * (p2[2] + p2[3])
    perdida = ambos & (p1[0] >= inf["prob_bosque_t1_min"]) & (pc >= inf["prob_cambio_min"])
    clase = np.zeros(pc.shape, "uint8")
    clase[perdida] = np.where(p2[3][perdida] > p2[2][perdida], 3, 2)
    dragado = ambos & (p1[1] >= 0.5) & (p2[3] >= 0.5) & (clase == 0)
    clase[dragado] = 4
    pc = np.where(dragado, p1[1] * p2[3], pc)
    return clase, np.where(ambos, pc, 0).astype("float32")


def alertas(clase: np.ndarray, pc: np.ndarray, phi: np.ndarray | None, rejilla: escenas.Rejilla,
            mmu_ha: float, meta: dict, prefijo: str = "IA") -> list[dict]:
    min_px = max(1, int(round(mmu_ha * 1e4 / rejilla.res ** 2)))
    lab, n = pol.componentes(clase > 0, min_px)
    if n == 0:
        return []
    geoms = pol.vectorizar(lab, rejilla.transform, rejilla.crs)
    hoy = dt.date.today().strftime("%Y%m%d")
    feats = []
    for i, (k, g) in enumerate(sorted(geoms.items(), key=lambda kv: -kv[1].area), start=1):
        m = lab == k
        votos = np.bincount(clase[m], minlength=5)
        tipo = 3 if votos[3] >= 0.3 * m.sum() else (4 if votos[4] > votos[2] else 2)
        g84 = pol.a_wgs84(g, rejilla.crs)
        c = g84.representative_point()
        ha = pol.area_ha(g84)
        phi_m = float(np.nanmean(phi[m])) if phi is not None else None
        props = {
            "id": f"{prefijo}-{hoy}-{i:03d}", "origen": "IA_PROPIA", "estado": "candidata",
            "tipo_amenaza": TIPOS[tipo], "clase": tipo, "perdida_bosque": tipo in (2, 3),
            "area_ha": round(ha, 2), "pixeles": int(m.sum()),
            "prob_media": round(float(pc[m].mean()), 3), "prob_max": round(float(pc[m].max()), 3),
            "phi_medio": None if phi_m is None else round(phi_m, 3),
            "posible_dinamica_fluvial": bool(phi_m is not None and phi_m > 0.6 and tipo == 2),
            "lon": round(c.x, 6), "lat": round(c.y, 6), "utm": pol.utm_texto(c.x, c.y),
            **pol.forma(g), **meta,
        }
        props["mensaje"] = (
            f"Candidata IA sin validar · {props['tipo_amenaza']} · {ha:.2f} ha".replace(".", ",")
            + f" · {c.y:.5f}, {c.x:.5f} · UTM {props['utm']} · T2 {meta.get('t2', '')}"
            + f" · https://www.google.com/maps?q={c.y:.5f},{c.x:.5f}")
        feats.append({"type": "Feature", "geometry": pol.geojson(g84), "properties": props})
    return feats


def principal() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--checkpoint", default=None)
    args = ap.parse_args()
    cfg = config.cargar(args.config)
    inf = cfg["inferencia"]
    seg = Segmentador(str(config.ruta(args.checkpoint or cfg["entrenamiento"]["checkpoint"])),
                      lado=inf["lado"], solape=inf["solape"])
    print("Modelo:", seg.descripcion)

    pilas, rej, perfil = {}, None, None
    for periodo in ("T1", "T2"):
        with rasterio.open(config.ruta(f"data/processed/{periodo}_compuesto.tif")) as src:
            pilas[periodo] = src.read().astype("float32")
            rej = escenas.Rejilla(src.crs.to_string(), src.transform, src.width, src.height)
            perfil = src.profile.copy()
    p1, v1 = seg.probabilidades(pilas["T1"])
    p2, v2 = seg.probabilidades(pilas["T2"])
    clase, pc = mapa_cambio(p1, p2, v1, v2, cfg)

    phi = None
    ruta_fluv = config.ruta("data/processed/fluvial.tif")
    if ruta_fluv.exists():
        with rasterio.open(ruta_fluv) as src:
            phi = src.read(3)

    perfil.update(count=2, dtype="uint8", nodata=None, predictor=2)
    salida_tif = config.ruta(inf["salida_raster"])
    with rasterio.open(salida_tif, "w", **perfil) as dst:
        dst.write(clase, 1)
        dst.write(np.round(pc * 100).astype("uint8"), 2)
        dst.set_band_description(1, "clase (2 deforestación, 3 minería, 4 indicio de dragado)")
        dst.set_band_description(2, "P_cambio x100")

    fechas = {}
    for periodo in ("T1", "T2"):
        man = config.ruta(f"data/raw/{periodo}/escenas.json")
        if man.exists():
            fechas[periodo] = [f["fecha"] for f in json.loads(man.read_text(encoding="utf-8"))["fechas"]]
    per = cfg["periodos"]
    meta = {"t1": f"{per['T1']['desde']}/{per['T1']['hasta']}", "t2": f"{per['T2']['desde']}/{per['T2']['hasta']}",
            "fechas_t1": fechas.get("T1", []), "fechas_t2": fechas.get("T2", []), "modelo": seg.descripcion}
    feats = alertas(clase, pc, phi, rej, inf["mmu_ha"], meta, prefijo="IA-NANAY")
    fc = {"type": "FeatureCollection", "name": "alertas_loreto", "crs_nota": "EPSG:4326",
          "aoi": cfg["aoi"], "generado": dt.datetime.now().isoformat(timespec="seconds"), "features": feats}
    salida_gj = config.ruta(inf["salida_geojson"])
    salida_gj.write_text(json.dumps(fc, ensure_ascii=False), encoding="utf-8")
    por_tipo: dict[str, list[float]] = {}
    for f in feats:
        por_tipo.setdefault(f["properties"]["tipo_amenaza"], []).append(f["properties"]["area_ha"])
    print(f"{len(feats)} candidatas ≥ {inf['mmu_ha']} ha → {salida_gj.name}")
    for t, areas in por_tipo.items():
        print(f"  {t}: {len(areas)} polígonos, {sum(areas):.1f} ha")


if __name__ == "__main__":
    principal()
