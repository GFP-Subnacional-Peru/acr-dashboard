"""Entrenamiento de la red de segmentación con Dice + Focal.

    python -m src.training.train [--epocas 30] [--arquitectura Unet] [--encoder resnet34]

    L = λ_D·L_Dice + λ_F·L_Focal
    L_Dice  = 1 − (1/K) Σ_k (2 Σ_i p_ik g_ik) / (Σ_i p_ik + Σ_i g_ik)
    L_Focal = −(1/N) Σ_i (1 − p_i,y_i)^γ · log p_i,y_i

Dice mira el solapamiento por clase y no se deja aplastar por el bosque, que es más del
90 % de los píxeles; Focal (Lin et al. 2017) apaga los píxeles fáciles con (1 − p)^γ y
concentra el gradiente en bordes y clases raras. Los píxeles 255 no cuentan en ninguna.
Guardo el punto de control con mejor mIoU de validación espacial.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from pathlib import Path

import albumentations as A
import numpy as np
import segmentation_models_pytorch as smp
import torch
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

from src import config
from src.models.segmentation_net import construir
from src.training import metricas

IGNORAR = 255


class Parches(Dataset):
    def __init__(self, rutas: list[Path], aumentar: bool, ruido: float = 0.05):
        self.rutas = rutas
        self.ruido = ruido if aumentar else 0.0
        self.aug = A.Compose([A.HorizontalFlip(p=0.5), A.VerticalFlip(p=0.5),
                              A.RandomRotate90(p=0.5), A.Transpose(p=0.5)]) if aumentar else None

    def __len__(self) -> int:
        return len(self.rutas)

    def __getitem__(self, i: int):
        d = np.load(self.rutas[i])
        x, y = d["x"].astype("float32"), d["y"]
        if self.aug is not None:
            r = self.aug(image=x.transpose(1, 2, 0), mask=y)
            x, y = r["image"].transpose(2, 0, 1), r["mask"]
        if self.ruido > 0:
            # Desplazamiento radiométrico por canal: imita la diferencia atmosférica residual
            # entre fechas que la corrección L2A no termina de quitar.
            x = x + np.random.normal(0, self.ruido, (x.shape[0], 1, 1)).astype("float32")
        return torch.from_numpy(np.ascontiguousarray(x)), torch.from_numpy(np.ascontiguousarray(y).astype(np.int64))


def pesos_muestreo(rutas: list[Path]) -> np.ndarray:
    """Los parches con minería o suelo desnudo salen más seguido: son las clases raras."""
    w = []
    for r in rutas:
        y = np.load(r)["y"]
        w.append(1.0 + 4.0 * float((y == 3).any()) + 2.0 * float((y == 2).any()))
    return np.asarray(w)


def evaluar(red, cargador, dispositivo, k: int, perdida) -> tuple[dict, float]:
    red.eval()
    cm = np.zeros((k, k), np.int64)
    total, n = 0.0, 0
    with torch.no_grad():
        for x, y in cargador:
            x, y = x.to(dispositivo), y.to(dispositivo)
            logits = red(x)
            total += float(perdida(logits, y)) * x.shape[0]
            n += x.shape[0]
            cm += metricas.confusion(logits.argmax(1).cpu().numpy(), y.cpu().numpy(), k)
    m = metricas.por_clase(cm)
    m["confusion"] = cm.tolist()
    return m, total / max(n, 1)


def principal() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--epocas", type=int, default=None)
    ap.add_argument("--arquitectura", default=None)
    ap.add_argument("--encoder", default=None)
    ap.add_argument("--pesos-encoder", default=None)
    ap.add_argument("--lote", type=int, default=None)
    ap.add_argument("--lr", type=float, default=None)
    ap.add_argument("--hilos", type=int, default=None)
    ap.add_argument("--tiles", default="data/tiles")
    ap.add_argument("--salida", default=None)
    args = ap.parse_args()

    cfg = config.cargar(args.config)
    mcfg, ecfg = dict(cfg["modelo"]), dict(cfg["entrenamiento"])
    for k_arg, k_cfg, d in (("arquitectura", "arquitectura", mcfg), ("encoder", "encoder", mcfg),
                            ("pesos_encoder", "pesos_encoder", mcfg), ("epocas", "epocas", ecfg),
                            ("lote", "lote", ecfg), ("lr", "lr", ecfg)):
        v = getattr(args, k_arg)
        if v is not None:
            d[k_cfg] = v
    torch.manual_seed(cfg["semilla"])
    np.random.seed(cfg["semilla"])
    if args.hilos:
        torch.set_num_threads(args.hilos)
    dispositivo = "cuda" if torch.cuda.is_available() else "cpu"

    raiz = config.carpeta(args.tiles)
    tr = sorted((raiz / "train").glob("*.npz"))
    va = sorted((raiz / "val").glob("*.npz"))
    if not tr or not va:
        raise SystemExit("Faltan parches: corre antes python -m src.data.weak_labels")
    stats = json.loads(config.ruta("data/processed/estadisticas.json").read_text(encoding="utf-8"))
    k = len(cfg["clases"])

    muestreador = WeightedRandomSampler(pesos_muestreo(tr), num_samples=len(tr), replacement=True)
    c_tr = DataLoader(Parches(tr, True), batch_size=ecfg["lote"], sampler=muestreador,
                      num_workers=ecfg["trabajadores"], drop_last=True)
    c_va = DataLoader(Parches(va, False), batch_size=ecfg["lote"], shuffle=False,
                      num_workers=ecfg["trabajadores"])

    red = construir(mcfg["arquitectura"], mcfg["encoder"], mcfg["canales"], k, mcfg["pesos_encoder"]).to(dispositivo)
    lp = ecfg["perdida"]
    dice = smp.losses.DiceLoss(mode="multiclass", ignore_index=IGNORAR)
    focal = smp.losses.FocalLoss(mode="multiclass", ignore_index=IGNORAR, gamma=lp["gamma"])

    def perdida(logits, y):
        return lp["dice"] * dice(logits, y) + lp["focal"] * focal(logits, y)

    opt = torch.optim.AdamW(red.parameters(), lr=ecfg["lr"], weight_decay=ecfg["peso_l2"])
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=ecfg["lr"],
                                                total_steps=ecfg["epocas"] * len(c_tr), pct_start=0.15)
    salida = config.ruta(args.salida or ecfg["checkpoint"])
    print(f"{mcfg['arquitectura']}-{mcfg['encoder']} · {len(tr)} parches de entrenamiento, {len(va)} de "
          f"validación · {dispositivo} · {torch.get_num_threads()} hilos")

    nombres = [cfg["clases"][i] for i in range(k)]
    mejor, sin_mejora, historial = -1.0, 0, []
    for epoca in range(1, ecfg["epocas"] + 1):
        t0 = time.time()
        red.train()
        suma, n = 0.0, 0
        for x, y in c_tr:
            x, y = x.to(dispositivo), y.to(dispositivo)
            opt.zero_grad(set_to_none=True)
            l = perdida(red(x), y)
            l.backward()
            opt.step()
            sched.step()
            suma += float(l.detach()) * x.shape[0]
            n += x.shape[0]
        m, l_va = evaluar(red, c_va, dispositivo, k, perdida)
        registro = {"epoca": epoca, "perdida_train": round(suma / max(n, 1), 4), "perdida_val": round(l_va, 4),
                    "miou": round(m["miou"], 4), "iou": m["iou"], "segundos": round(time.time() - t0, 1)}
        historial.append(registro)
        print(f"época {epoca}/{ecfg['epocas']} · pérdida {registro['perdida_train']:.3f}/{l_va:.3f} · "
              + " ".join(f"{nm.split('/')[0]} {v:.2f}" for nm, v in zip(nombres, m["iou"]))
              + f" · mIoU {m['miou']:.3f} · {registro['segundos']:.0f} s", flush=True)
        if m["miou"] > mejor:
            mejor, sin_mejora = m["miou"], 0
            torch.save({"modelo": {"arquitectura": mcfg["arquitectura"], "encoder": mcfg["encoder"],
                                   "canales": mcfg["canales"], "clases": k},
                        "pesos": red.state_dict(), "estadisticas": stats,
                        "canales": config.nombres_canales(cfg), "clases": cfg["clases"],
                        "epoca": epoca, "metricas_val": m, "fecha": dt.datetime.now().isoformat(timespec="seconds"),
                        "entrenamiento": {k2: v for k2, v in ecfg.items() if k2 != "checkpoint"}}, salida)
        else:
            sin_mejora += 1
            if sin_mejora >= ecfg["paciencia"]:
                print(f"Sin mejora en {sin_mejora} épocas: paro")
                break

    informe = {"mejor_miou_val": round(mejor, 4), "historial": historial, "checkpoint": str(salida),
               "parches": {"train": len(tr), "val": len(va)}, "nota": (
                   "Validación contra etiquetas débiles en bloques espaciales separados: mide cuánto "
                   "aprende la red las reglas y su contexto, no la exactitud frente al campo.")}
    salida.with_name("informe_segmentacion.json").write_text(json.dumps(informe, indent=2, ensure_ascii=False),
                                                              encoding="utf-8")
    print(f"Mejor mIoU de validación {mejor:.3f} → {salida}")


if __name__ == "__main__":
    principal()
