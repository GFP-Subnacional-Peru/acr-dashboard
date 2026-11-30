"""Sugerencia de clase y causa para una alerta ya detectada (GeoBosques u otra fuente).

Junto evidencia que el especialista puede revisar una por una:
    ΔNDVI, ΔNBR   caída de verdor y de agua en el dosel entre T1 y T2 (mediana en el polígono)
    Δw            cambio de la fracción de agua dentro del polígono (MNDWI ≥ 0,1)
    Φ             índice de dinámica fluvial (src/preprocessing/fluvial.py)
    τ             turbidez anómala en el río a menos de 1 km (z robusto del rojo)
    pozas         agua nueva y aislada del cauce a menos de 300 m, típica del frente minero
    w, Λ          ancho equivalente 2A/P y elongación P²/4πA (trocha: Λ alto, w chico)
    p_red         probabilidades de la red de segmentación en T1 y T2, si hay modelo

Pérdida: agregación de log-odds de las dos fuentes,
    logit P = ½·logit P_esp + ½·logit P_red,   P_esp = σ(−(ΔNDVI + 0,15)/0,05),
    P_red = p₁(bosque)·(1 − p₂(bosque))  (cubre también bosque → agua, que es pérdida natural).
Causa: softmax de puntajes lineales en la evidencia, con pesos fijados a mano y escritos en
ARCHITECTURE.md. Si training/train_model.py dejó un calibrador entrenado con el histórico
validado, lo que ese histórico permite calibrar (pérdida sí/no y río frente a gente) sale
del calibrador; lo demás queda marcado como heurístico.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import numpy as np
import pyproj
from affine import Affine
from rasterio.features import geometry_mask
from scipy import ndimage
from shapely.geometry import mapping, shape
from shapely.ops import transform as transformar

from src import config
from src.data import escenas, par
from src.data.weak_labels import reglas_fecha
from src.inference import poligonos as pol
from src.preprocessing import fluvial
from src.preprocessing.cloud_and_indices import apilar, mascara_valida

CAUSAS = ("Minería aluvial", "Agricultura migratoria", "Apertura de trocha", "Cambio fluvial natural")
# atd.cat_causa (V2__catalogos.sql)
CAUSA_ID = {"Minería aluvial": 6, "Agricultura migratoria": 1, "Apertura de trocha": 10,
            "Cambio fluvial natural": 14, "Sin pérdida aparente": 99}
ANTROPICAS = CAUSAS[:3]


def sigmoide(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(min(x, 50.0), -50.0)))


def logit(p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def rejilla_para(geom84, res: float = 10.0, min_px: int = 192, margen_m: float = 600,
                 max_px: int = 768) -> tuple[escenas.Rejilla, object]:
    c = geom84.centroid
    crs = escenas.zona_utm(c.x, c.y)
    g = transformar(pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform, geom84)
    xmin, ymin, xmax, ymax = g.bounds
    lado = int(min(max(min_px, math.ceil((max(xmax - xmin, ymax - ymin) + 2 * margen_m) / res)), max_px))
    lado += lado % 2
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    x0 = math.floor((cx - lado * res / 2) / res) * res
    y1 = math.ceil((cy + lado * res / 2) / res) * res
    return escenas.Rejilla(crs, Affine(res, 0, x0, 0, -res, y1), lado, lado), g


def leer(item, rej: escenas.Rejilla, fuente: str, cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    refl, scl = escenas.leer_escena(item, rej, fuente)
    valido = mascara_valida(scl, cfg["nubes"]["scl_invalidas"], cfg["nubes"]["dilatacion_px"]) & np.isfinite(refl[0])
    pila = apilar(refl, cfg["indices"])
    pila[:, ~valido] = np.nan
    return pila, valido


def evidencias(t1, t2, v1, v2, poli, g_utm, rej, cfg, phi=None, p1=None, p2=None) -> dict:
    nombres = config.nombres_canales(cfg)
    ix = {n: k for k, n in enumerate(nombres)}
    dentro = poli & v1 & v2
    n_poli = int(poli.sum())
    ev: dict = {"fraccion_valida": round(float(dentro.sum() / max(n_poli, 1)), 3), "pixeles_poligono": n_poli}
    ev.update(pol.forma(g_utm))
    ev["area_ha"] = round(pol.area_ha(transformar(
        pyproj.Transformer.from_crs(rej.crs, "EPSG:4326", always_xy=True).transform, g_utm)), 3)
    if dentro.sum() < 4 or ev["fraccion_valida"] < 0.25:
        ev["insuficiente"] = True
        return ev

    def med(a):
        return round(float(np.median(a[dentro])), 4)

    ev["delta_ndvi"] = med(t2[ix["NDVI"]] - t1[ix["NDVI"]])
    ev["delta_nbr"] = med(t2[ix["NBR"]] - t1[ix["NBR"]])
    ev["delta_mndwi"] = med(t2[ix["MNDWI"]] - t1[ix["MNDWI"]])
    ev["ndvi_t1"] = med(t1[ix["NDVI"]])
    ev["bsi_t2"] = med(t2[ix["BSI"]])

    e1 = reglas_fecha(t1, nombres, cfg, rej.res)
    e2 = reglas_fecha(t2, nombres, cfg, rej.res)
    ev["agua_t1"] = round(float(e1["agua"][dentro].mean()), 3)
    ev["agua_t2"] = round(float(e2["agua"][dentro].mean()), 3)
    rio = e1["rio"] | e2["rio"]
    ev["distancia_rio_m"] = (round(float((ndimage.distance_transform_edt(~rio) * rej.res)[poli].min()), 1)
                             if rio.any() else None)
    d_poli = ndimage.distance_transform_edt(~poli) * rej.res
    cerca_1km, cerca_300 = d_poli <= 1000, (d_poli <= 300) & ~poli
    ev["turbidez_px_t1"] = int((e1["turbia"] & cerca_1km).sum())
    ev["turbidez_px_t2"] = int((e2["turbia"] & cerca_1km).sum())
    ev["agua_nueva_aislada_px"] = int((e2["agua"] & ~e1["agua"] & ~rio & cerca_300 & v1 & v2).sum())
    zona = (poli | cerca_300) & v2
    ev["mineria_reglas_t2"] = round(float(e2["mineria"][zona].mean()) if zona.any() else 0.0, 4)

    if phi is not None:
        ev["phi"] = round(float(np.nanmean(phi[poli])), 3)
    if p1 is not None and p2 is not None:
        ev["p1_bosque"] = round(float(p1[0][dentro].mean()), 3)
        ev["p2_bosque"] = round(float(p2[0][dentro].mean()), 3)
        ev["p2_suelo"] = round(float(p2[2][dentro].mean()), 3)
        ev["p2_mineria"] = round(float(p2[3][dentro].mean()), 3)
        ev["p2_agua"] = round(float(p2[1][dentro].mean()), 3)
        ev["p_perdida_red"] = round(float((p1[0] * (1 - p2[0]))[dentro].mean()), 3)
    return ev


def rasgos(ev: dict) -> dict:
    """Variables en [0, 1] que entran a los puntajes y al calibrador."""
    d_rio = ev.get("distancia_rio_m")
    lam, w = ev.get("elongacion", 1.0), ev.get("ancho_equivalente_m", 100.0)
    turbia = ev.get("turbidez_px_t2", 0) >= 20 and ev.get("turbidez_px_t2", 0) > 2 * ev.get("turbidez_px_t1", 0)
    return {
        "s": float(np.clip(-ev.get("delta_ndvi", 0.0) / 0.4, 0, 1)),
        "phi": float(ev.get("phi", 0.0) or 0.0),
        "dw": float(max(ev.get("agua_t2", 0.0) - ev.get("agua_t1", 0.0), 0.0)),
        "pr": math.exp(-d_rio / 500) if d_rio is not None else 0.0,
        "pozas": min(ev.get("agua_nueva_aislada_px", 0) / 30, 1.0),
        "tau": 1.0 if turbia else 0.0,
        "relave": min(ev.get("mineria_reglas_t2", 0.0) / 0.05, 1.0),
        "mseg": float(ev.get("p2_mineria", 0.0)),
        "kappa": sigmoide((lam - 4) / 0.8) * sigmoide((45 - w) / 8),
    }


def puntajes(r: dict) -> dict[str, float]:
    return {
        "Minería aluvial": -1.5 + 2.5 * r["mseg"] + 1.5 * r["pozas"] + 1.2 * r["tau"] + 1.0 * r["relave"]
        + 0.8 * r["pr"] * (1 - r["phi"]),
        "Agricultura migratoria": -0.5 + 1.5 * r["s"] + 1.0 * (1 - r["kappa"]) * (1 - r["phi"]) - 1.0 * r["dw"],
        "Apertura de trocha": -2.0 + 3.0 * r["kappa"] + 0.5 * r["s"],
        "Cambio fluvial natural": -1.0 + 3.0 * r["phi"] + 2.5 * r["dw"] + 0.8 * r["pr"] - 1.5 * r["pozas"]
        - 1.5 * r["mseg"],
    }


def softmax(d: dict[str, float]) -> dict[str, float]:
    m = max(d.values())
    e = {k: math.exp(v - m) for k, v in d.items()}
    s = sum(e.values())
    return {k: v / s for k, v in e.items()}


def vector_calibrador(ev: dict, r: dict, L: dict) -> list[float]:
    p_esp = sigmoide(-(ev.get("delta_ndvi", 0.0) + 0.15) / 0.05)
    return [logit(p_esp), logit(ev.get("p_perdida_red", p_esp)), ev.get("delta_nbr", 0.0), ev.get("fraccion_valida", 0.0),
            r["phi"], r["dw"], r["pr"], r["kappa"], r["s"],
            L["Cambio fluvial natural"] - max(L[c] for c in ANTROPICAS)]


RASGOS_CALIBRADOR = ["logit_p_esp", "logit_p_red", "delta_nbr", "fraccion_valida", "phi", "dw", "pr",
                     "kappa", "s", "L_rio_menos_L_antropica"]


def decidir(ev: dict, calibrador: dict | None = None) -> dict:
    if ev.get("insuficiente"):
        return {"clase": "Indeterminado", "causa_probable": None, "causa_id": None, "confianza": 0.0,
                "nivel": "Bajo", "probabilidades": {}, "calibrado": False}
    r = rasgos(ev)
    L = puntajes(r)
    p_esp = sigmoide(-(ev["delta_ndvi"] + 0.15) / 0.05)
    if "p_perdida_red" in ev:
        p_perdida = sigmoide(0.5 * logit(p_esp) + 0.5 * logit(ev["p_perdida_red"]))
    else:
        p_perdida = p_esp
    p_causa = softmax(L)
    calibrado = False
    if calibrador is not None:
        x = np.asarray([vector_calibrador(ev, r, L)])
        p_perdida = float(calibrador["perdida"].predict_proba(x)[0, 1])
        if calibrador.get("rio") is not None:
            p_rio = float(calibrador["rio"].predict_proba(x)[0, 1])
            antrop = softmax({c: L[c] for c in ANTROPICAS})
            p_causa = {**{c: (1 - p_rio) * antrop[c] for c in ANTROPICAS}, "Cambio fluvial natural": p_rio}
        calibrado = True
    if p_perdida >= 0.5:
        causa = max(p_causa, key=p_causa.get)
        clase, conf = "Pérdida de bosque", p_perdida * p_causa[causa]
    else:
        causa, clase, conf = "Sin pérdida aparente", "Sin pérdida aparente", 1 - p_perdida
    conf = round(100 * conf, 1)
    return {"clase": clase, "causa_probable": causa, "causa_id": CAUSA_ID.get(causa), "confianza": conf,
            "nivel": "Alto" if conf >= 80 else ("Medio" if conf >= 60 else "Bajo"),
            "prob_perdida": round(p_perdida, 3), "probabilidades": {k: round(v, 3) for k, v in p_causa.items()},
            "rasgos": {k: round(v, 3) for k, v in r.items()}, "calibrado": calibrado}


def cargar_calibrador(ruta: Path) -> dict | None:
    if not ruta.exists():
        return None
    import joblib

    return joblib.load(ruta)


def analizar(geom84, escena_antes: str | None, escena_despues: str | None, fecha: dt.date | None,
             cfg: dict, segmentador=None, calibrador: dict | None = None) -> dict:
    """Lee el par, arma la evidencia y decide. Devuelve también lo leído, para reusarlo al entrenar."""
    advertencias: list[str] = []
    c = geom84.representative_point()
    if escena_antes and escena_despues:
        it1 = escenas.item_por_id(escena_antes, par.fuente_de(escena_antes))
        it2 = escenas.item_por_id(escena_despues, par.fuente_de(escena_despues))
        f1, f2 = par.fuente_de(escena_antes), par.fuente_de(escena_despues)
    else:
        if fecha is None:
            raise ValueError("Sin escenas ni fecha de detección no puedo armar el par T1/T2")
        it1, it2 = par.elegir(c.x, c.y, fecha, "es")
        f1 = f2 = "es"
        if it1 is None or it2 is None:
            return {"clase": "Indeterminado", "causa_probable": None, "causa_id": None, "confianza": 0.0,
                    "nivel": "Bajo", "probabilidades": {}, "calibrado": False, "evidencias": {},
                    "escenas": {"antes": getattr(it1, "id", None), "despues": getattr(it2, "id", None)},
                    "advertencias": ["No hay escena Sentinel-2 con nubosidad ≤ 30 % en la ventana del visor"]}
    rej, g_utm = rejilla_para(geom84)
    t1, v1 = leer(it1, rej, f1, cfg)
    t2, v2 = leer(it2, rej, f2, cfg)
    poli = geometry_mask([mapping(g_utm)], out_shape=(rej.alto, rej.ancho), transform=rej.transform, invert=True)
    if not poli.any():
        poli[rej.alto // 2, rej.ancho // 2] = True
    e1 = reglas_fecha(t1, config.nombres_canales(cfg), cfg, rej.res)
    e2 = reglas_fecha(t2, config.nombres_canales(cfg), cfg, rej.res)
    try:
        phi = fluvial.calcular(rej, cfg, [e1["agua"], e2["agua"]])["phi"]
    except RuntimeError:
        phi = None
        advertencias.append("Sin índice fluvial: no hubo JRC ni agua local")
    p1 = p2 = None
    if segmentador is not None:
        p1, _ = segmentador.probabilidades(t1)
        p2, _ = segmentador.probabilidades(t2)
    else:
        advertencias.append("Sin red de segmentación cargada: solo evidencia espectral y de forma")
    ev = evidencias(t1, t2, v1, v2, poli, g_utm, rej, cfg, phi, p1, p2)
    dec = decidir(ev, calibrador)
    if not dec["calibrado"]:
        advertencias.append("Confianza heurística: todavía no está calibrada contra el histórico validado")
    if ev.get("insuficiente"):
        advertencias.append(f"Solo {ev['fraccion_valida']:.0%} del polígono se ve sin nubes en las dos fechas")
    dec.update({
        "evidencias": ev,
        "escenas": {"antes": it1.id, "despues": it2.id, "fecha_antes": str(escenas.fecha(it1)),
                    "fecha_despues": str(escenas.fecha(it2)),
                    "nubes_antes": it1.properties.get("eo:cloud_cover"),
                    "nubes_despues": it2.properties.get("eo:cloud_cover")},
        "modelo": {"segmentacion": segmentador.descripcion if segmentador else None,
                   "calibrador": bool(dec["calibrado"])},
        "advertencias": advertencias,
    })
    return dec


def geometria(geojson: dict):
    g = shape(geojson)
    if g.is_empty:
        raise ValueError("Geometría vacía")
    return g if g.is_valid else g.buffer(0)
