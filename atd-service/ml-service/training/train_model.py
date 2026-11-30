"""Afinado con el histórico validado y calibrador de fusión.

    python training/train_model.py [--verdad data/labels/verdad_campo.geojson]
                                   [--max 80] [--solo-calibrador]

1. Sobre el checkpoint de segmentación (etiquetas débiles) afino unos pocos epochs con
   Dice+Focal, usando como máscara el polígono validado (clase 2/3 o 255 si es falsa).
2. Para cada alerta del histórico armo la evidencia de classify-alert y entreno dos
   regresiones logísticas: pérdida sí/no y río frente a antrópica. Guardo
   models/fusion.joblib; classify-alert lo usa cuando existe.

La métrica del calibrador sale con intervalo de Wilson; no la presento como accuracy
del sistema ATD.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config  # noqa: E402
from src.data import escenas  # noqa: E402
from src.inference import sugerencia  # noqa: E402
from src.models.segmentation_net import construir, cargar  # noqa: E402
from src.preprocessing.cloud_and_indices import normalizar  # noqa: E402
from src.training import metricas  # noqa: E402


def geom(f: dict):
    return sugerencia.geometria(f["geometry"])


def afinar(cfg: dict, feats: list[dict], ckpt: Path, epocas: int, lote: int) -> Path:
    dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
    red, meta = cargar(str(ckpt), dispositivo)
    stats = meta["estadisticas"]
    import segmentation_models_pytorch as smp

    dice = smp.losses.DiceLoss(mode="multiclass", ignore_index=255)
    focal = smp.losses.FocalLoss(mode="multiclass", ignore_index=255, gamma=2.0)
    opt = torch.optim.AdamW(red.parameters(), lr=1e-4, weight_decay=1e-4)
    red.train()
    usados = 0
    for epoca in range(1, epocas + 1):
        rng = np.random.default_rng(cfg["semilla"] + epoca)
        orden = rng.permutation(len(feats))
        perdida_acum, n = 0.0, 0
        for i in orden:
            p = feats[i]["properties"]
            if p.get("clase_motor") is None and p.get("resultado") != "falsa":
                continue
            g = geom(feats[i])
            fecha = p.get("fecha_imagen")
            if not fecha:
                continue
            try:
                r = sugerencia.analizar(g, p.get("escena_antes"), p.get("escena_despues"),
                                        dt.date.fromisoformat(fecha[:10]), cfg, None, None)
            except Exception:  # noqa: BLE001 - una alerta sin escena no corta el afinado
                continue
            # Releer T2 para el parche (analizar ya validó el par).
            it2 = escenas.item_por_id(r["escenas"]["despues"],
                                      "pc" if "_MSIL2A_" in r["escenas"]["despues"] else "es")
            rej, g_utm = sugerencia.rejilla_para(g, max_px=256)
            t2, v2 = sugerencia.leer(it2, rej, "pc" if "_MSIL2A_" in it2.id else "es", cfg)
            z, valido = normalizar(t2, stats)
            from rasterio.features import geometry_mask
            from shapely.geometry import mapping

            poli = geometry_mask([mapping(g_utm)], out_shape=(rej.alto, rej.ancho),
                                 transform=rej.transform, invert=True)
            y = np.full((rej.alto, rej.ancho), 255, "int64")
            if p.get("resultado") == "falsa":
                y[poli & valido] = 0  # el especialista dijo que no hubo pérdida: bosque
            else:
                y[poli & valido] = int(p["clase_motor"])
            if (y != 255).sum() < 20:
                continue
            x = torch.from_numpy(z[None]).to(dispositivo)
            yt = torch.from_numpy(y[None]).to(dispositivo)
            peso = float(p.get("peso", 1.0))
            opt.zero_grad(set_to_none=True)
            logits = red(x)
            l = peso * (dice(logits, yt) + focal(logits, yt))
            l.backward()
            opt.step()
            perdida_acum += float(l)
            n += 1
            usados += 1
            if n >= lote * 8:
                break
        print(f"afinado época {epoca}: pérdida {perdida_acum / max(n, 1):.3f} · {n} alertas")
    salida = config.ruta("models/checkpoints/afinada_campo.pt")
    torch.save({"modelo": meta["modelo"], "pesos": red.state_dict(), "estadisticas": stats,
                "canales": meta.get("canales"), "clases": meta.get("clases"),
                "epoca": f"afinado/{epocas}", "fecha": dt.datetime.now().isoformat(timespec="seconds"),
                "metricas_val": meta.get("metricas_val", {}), "origen": "verdad_campo"}, salida)
    print(f"Checkpoint afinado ({usados} pasos) → {salida}")
    return salida


def calibrar(cfg: dict, feats: list[dict], segmentador, max_n: int) -> Path:
    X, y_perdida, y_rio, grupos, codigos = [], [], [], [], []
    for i, f in enumerate(feats[:max_n]):
        p = f["properties"]
        fecha = p.get("fecha_imagen")
        if not fecha or p.get("resultado") not in ("antropica", "natural", "falsa"):
            continue
        try:
            r = sugerencia.analizar(geom(f), p.get("escena_antes"), p.get("escena_despues"),
                                    dt.date.fromisoformat(fecha[:10]), cfg, segmentador, None)
        except Exception as e:  # noqa: BLE001
            print(f"  salto {p['codigo']}: {e.__class__.__name__}")
            continue
        if r.get("clase") == "Indeterminado":
            continue
        L = sugerencia.puntajes(r["rasgos"])
        X.append(sugerencia.vector_calibrador(r["evidencias"], r["rasgos"], L))
        y_perdida.append(1 if p["resultado"] in ("antropica", "natural") else 0)
        y_rio.append(1 if p.get("causa_motor") == "Cambio fluvial natural" else 0)
        grupos.append(p.get("acr_codigo") or p["codigo"][:7])
        codigos.append(p["codigo"])
        print(f"  {len(X):3d}/{max_n} {p['codigo']}  ΔNDVI={r['evidencias'].get('delta_ndvi')}  "
              f"Φ={r['evidencias'].get('phi')}  → {p.get('causa_motor') or p['resultado']}", flush=True)

    X = np.asarray(X, float)
    y_perdida = np.asarray(y_perdida)
    y_rio = np.asarray(y_rio)
    grupos = np.asarray(grupos)
    if len(X) < 20:
        raise SystemExit(f"Solo {len(X)} alertas con par usable; necesito al menos 20")

    gss = GroupShuffleSplit(n_splits=1, test_size=0.3, random_state=cfg["semilla"])
    tr, te = next(gss.split(X, y_perdida, grupos))

    def tubo():
        return Pipeline([("escala", StandardScaler()),
                         ("logit", LogisticRegression(max_iter=2000, class_weight="balanced", C=0.5))])

    perdida = tubo().fit(X[tr], y_perdida[tr])
    pred = perdida.predict(X[te])
    aciertos = int((pred == y_perdida[te]).sum())
    lo, hi = metricas.wilson(aciertos, len(te))
    print(f"Calibrador pérdida: acierto {aciertos}/{len(te)} = {aciertos / len(te):.1%} "
          f"(Wilson 95 % [{lo:.1%}, {hi:.1%}])")

    rio = None
    mask = y_perdida == 1
    if mask.sum() >= 20 and y_rio[mask].sum() >= 5 and (1 - y_rio[mask]).sum() >= 5:
        tr2 = [i for i in tr if y_perdida[i] == 1]
        te2 = [i for i in te if y_perdida[i] == 1]
        if len(tr2) >= 10 and len(te2) >= 5:
            rio = tubo().fit(X[tr2], y_rio[tr2])
            pred_r = rio.predict(X[te2])
            a = int((pred_r == y_rio[te2]).sum())
            lo2, hi2 = metricas.wilson(a, len(te2))
            print(f"Calibrador río vs antrópica: {a}/{len(te2)} = {a / len(te2):.1%} "
                  f"(Wilson 95 % [{lo2:.1%}, {hi2:.1%}])")

    salida = config.ruta("models/fusion.joblib")
    joblib.dump({"perdida": perdida, "rio": rio, "rasgos": sugerencia.RASGOS_CALIBRADOR,
                 "n": len(X), "codigos_ejemplo": codigos[:10],
                 "fecha": dt.datetime.now().isoformat(timespec="seconds"),
                 "nota": ("Acuerdo con la clasificación del especialista en un hold-out espacial. "
                          "No es accuracy global del sistema ATD.")}, salida)
    print(f"→ {salida}")
    return salida


def principal() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--verdad", default="data/labels/verdad_campo.geojson")
    ap.add_argument("--checkpoint", default=None)
    ap.add_argument("--max", type=int, default=80, help="Máximo de alertas para el calibrador")
    ap.add_argument("--epocas-afinado", type=int, default=2)
    ap.add_argument("--solo-calibrador", action="store_true")
    ap.add_argument("--solo-afinado", action="store_true")
    args = ap.parse_args()
    cfg = config.cargar(args.config)
    feats = json.loads(config.ruta(args.verdad).read_text(encoding="utf-8"))["features"]
    # Priorizo Loreto (dominio del motor) y las constatadas.
    feats.sort(key=lambda f: (0 if f["properties"].get("region") == "loreto" else 1,
                              0 if f["properties"].get("constatada") else 1,
                              f["properties"]["codigo"]))
    ckpt = config.ruta(args.checkpoint or cfg["entrenamiento"]["checkpoint"])
    if not args.solo_calibrador:
        if not ckpt.exists():
            raise SystemExit(f"Falta el checkpoint {ckpt}: corre antes python -m src.training.train")
        ckpt = afinar(cfg, feats, ckpt, args.epocas_afinado, cfg["entrenamiento"]["lote"])
    if args.solo_afinado:
        return
    segmentador = None
    if ckpt.exists():
        from src.inference.predictor import Segmentador

        segmentador = Segmentador(str(ckpt), lado=cfg["inferencia"]["lado"], solape=cfg["inferencia"]["solape"])
    calibrar(cfg, feats, segmentador, args.max)


if __name__ == "__main__":
    principal()
