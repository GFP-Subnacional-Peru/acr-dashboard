"""Métricas de segmentación sobre la matriz de confusión acumulada.

IoU_k = TP / (TP + FP + FN)        F1_k = 2TP / (2TP + FP + FN) = 2·IoU/(1 + IoU)
mIoU  = promedio de IoU_k sobre las clases presentes en la referencia.

Para proporciones (acierto, precisión) reporto el intervalo de Wilson al 95 %, que no se
sale de [0, 1] ni colapsa cuando n es chico:
    (p̂ + z²/2n ± z·√(p̂(1−p̂)/n + z²/4n²)) / (1 + z²/n),  z = 1,96
"""
from __future__ import annotations

import math

import numpy as np


def confusion(pred: np.ndarray, ref: np.ndarray, k: int, ignorar: int = 255) -> np.ndarray:
    ok = ref != ignorar
    return np.bincount(ref[ok].astype(np.int64) * k + pred[ok].astype(np.int64),
                       minlength=k * k).reshape(k, k)


def por_clase(cm: np.ndarray) -> dict:
    tp = np.diag(cm).astype(float)
    fp = cm.sum(axis=0) - tp
    fn = cm.sum(axis=1) - tp
    with np.errstate(invalid="ignore", divide="ignore"):
        iou = tp / (tp + fp + fn)
        f1 = 2 * tp / (2 * tp + fp + fn)
        precision = tp / (tp + fp)
        sensibilidad = tp / (tp + fn)
    presentes = cm.sum(axis=1) > 0
    return {
        "iou": np.nan_to_num(iou).round(4).tolist(),
        "f1": np.nan_to_num(f1).round(4).tolist(),
        "precision": np.nan_to_num(precision).round(4).tolist(),
        "sensibilidad": np.nan_to_num(sensibilidad).round(4).tolist(),
        "soporte": cm.sum(axis=1).astype(int).tolist(),
        "miou": float(np.nanmean(iou[presentes])) if presentes.any() else 0.0,
        "exactitud_pixel": float(tp.sum() / max(cm.sum(), 1)),
    }


def wilson(aciertos: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = aciertos / n
    centro = (p + z * z / (2 * n)) / (1 + z * z / n)
    medio = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centro - medio), min(1.0, centro + medio)


def ece(prob: np.ndarray, acierto: np.ndarray, bins: int = 10) -> float:
    """Error de calibración esperado: Σ_b (n_b/n)·|acierto_b − confianza_b|."""
    prob, acierto = np.asarray(prob, float), np.asarray(acierto, float)
    bordes = np.linspace(0, 1, bins + 1)
    total = 0.0
    for a, b in zip(bordes[:-1], bordes[1:]):
        m = (prob > a) & (prob <= b) if a > 0 else (prob >= a) & (prob <= b)
        if m.any():
            total += m.mean() * abs(acierto[m].mean() - prob[m].mean())
    return float(total)
