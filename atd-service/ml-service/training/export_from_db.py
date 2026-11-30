"""Exporta el histórico validado del ATD como verdad de referencia para entrenar.

    python training/export_from_db.py                       # PostGIS (ATD_DB_* o el docker-compose local)
    python training/export_from_db.py --api https://acr-atd.onrender.com/api/atd

Cada alerta validada sale con su causa, si se constató en campo (tiene foto_campo) y, en
modo base de datos, las escenas Sentinel-2 antes/después que vio el especialista. La API
pública no expone escenas; train_model las busca con la misma regla del visor.

Peso de muestra: 1 si la validó en gabinete, 2 si además se constató en campo.
Salida: data/labels/verdad_campo.geojson
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config  # noqa: E402

# Causas del catálogo atd.cat_causa (V2__catalogos.sql) → causa del motor.
CAUSA_MOTOR = {
    6: "Minería aluvial",
    1: "Agricultura migratoria",
    2: "Agricultura migratoria",
    10: "Apertura de trocha",
    14: "Cambio fluvial natural",
    99: "Sin pérdida",
}
CLASE_MOTOR = {6: 3}

SQL = """
SELECT a.codigo, r.codigo AS region, a.acr_codigo, a.ambito, a.fecha_imagen, a.fecha_imagen_ant,
       a.superficie_ha, a.causa_id, c.nombre AS causa, c.resultado,
       EXISTS (SELECT 1 FROM evidencia v WHERE v.alerta_id = a.id AND v.tipo = 'foto_campo') AS constatada,
       (SELECT e.escena_id FROM escena e
         WHERE e.alerta_id = a.id AND e.momento = 'antes' AND e.proveedor = 'sentinel2') AS escena_antes,
       (SELECT e.escena_id FROM escena e
         WHERE e.alerta_id = a.id AND e.momento = 'despues' AND e.proveedor = 'sentinel2') AS escena_despues,
       ST_AsGeoJSON(a.geom, 6) AS geom
  FROM alerta a
  JOIN region r ON r.id = a.region_id
  JOIN cat_causa c ON c.id = a.causa_id
 WHERE a.estado = 'validada'
 ORDER BY a.codigo
"""


def registro(p: dict) -> dict:
    causa_id = p.get("causa_id")
    resultado = p.get("resultado")
    es_perdida = resultado in ("antropica", "natural")
    causa = CAUSA_MOTOR.get(causa_id, "Otra antrópica" if resultado == "antropica" else None)
    if causa_id == 14 and p.get("region") != "loreto":
        # En las ACR de montaña (San Martín, Cusco) lo natural suele ser deslizamiento, no río.
        causa = "Natural no fluvial"
    return {
        **p,
        "es_perdida": es_perdida,
        "causa_motor": causa,
        "clase_motor": CLASE_MOTOR.get(causa_id, 2 if resultado == "antropica" else None),
        "peso": 2.0 if p.get("constatada") else 1.0,
    }


def desde_base() -> list[dict]:
    import psycopg

    con = psycopg.connect(
        host=os.environ.get("ATD_DB_HOST", "localhost"), port=os.environ.get("ATD_DB_PORT", "5433"),
        dbname=os.environ.get("ATD_DB_NAME", "atd"), user=os.environ.get("ATD_DB_USER", "atd"),
        password=os.environ.get("ATD_DB_PASSWORD", "atd_local"), connect_timeout=8,
        options="-c search_path=atd,public")
    with con, con.cursor() as cur:
        cur.execute(SQL)
        cols = [d.name for d in cur.description]
        filas = [dict(zip(cols, f)) for f in cur.fetchall()]
    feats = []
    for f in filas:
        geom = json.loads(f.pop("geom"))
        for k in ("fecha_imagen", "fecha_imagen_ant"):
            f[k] = f[k].isoformat() if f[k] else None
        f["superficie_ha"] = float(f["superficie_ha"])
        feats.append({"type": "Feature", "geometry": geom, "properties": registro(f)})
    return feats


def pedir(url: str, intentos: int = 4):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "gfp-atd-ml-service/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception:  # noqa: BLE001 - Render free tarda en despertar
            if i == intentos - 1:
                raise
            time.sleep(10 * (i + 1))


def desde_api(api: str) -> list[dict]:
    feats, vistos = [], set()
    territorios = pedir(f"{api}/territorios")
    region = {t["codigo"]: t.get("region") for t in territorios}
    for acr in [t["codigo"] for t in territorios if t.get("tipo") == "ACR"]:
        for per in pedir(f"{api}/periodos?acr={acr}&ambito=ambos"):
            col = pedir(f"{api}/alertas?acr={acr}&ambito=ambos&anio={per['anio']}&mes={per['mes']}")
            for f in col.get("features") or []:
                p = f["properties"]
                if p["codigo"] in vistos or p.get("estado") != "validada":
                    continue
                vistos.add(p["codigo"])
                props = {"codigo": p["codigo"], "region": region.get(acr), "acr_codigo": acr, "ambito": p.get("ambito"),
                         "fecha_imagen": (p.get("fecha_imagen") or "")[:10] or None, "fecha_imagen_ant": None,
                         "superficie_ha": p.get("superficie_ha"), "causa_id": p.get("causa_id"),
                         "causa": p.get("causa"), "resultado": p.get("resultado"),
                         "constatada": bool(p.get("con_foto")), "escena_antes": None, "escena_despues": None}
                feats.append({"type": "Feature", "geometry": f["geometry"], "properties": registro(props)})
        print(f"  {acr}: acumuladas {len(feats)} validadas", flush=True)
    return feats


def principal() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default=None, help="URL base de la API pública en lugar de la base")
    ap.add_argument("--salida", default="data/labels/verdad_campo.geojson")
    args = ap.parse_args()
    feats = desde_api(args.api.rstrip("/")) if args.api else desde_base()
    salida = config.ruta(args.salida)
    salida.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False),
                      encoding="utf-8")
    n = len(feats)
    perdida = sum(f["properties"]["es_perdida"] for f in feats)
    constatadas = sum(f["properties"]["constatada"] for f in feats)
    causas: dict[str, int] = {}
    for f in feats:
        c = f["properties"]["causa_motor"] or "sin mapear"
        causas[c] = causas.get(c, 0) + 1
    print(f"{n} validadas · {perdida} con pérdida · {n - perdida} sin pérdida · {constatadas} constatadas en campo")
    print("  por causa del motor:", ", ".join(f"{k} {v}" for k, v in sorted(causas.items(), key=lambda kv: -kv[1])))
    print(f"→ {salida}")


if __name__ == "__main__":
    principal()
