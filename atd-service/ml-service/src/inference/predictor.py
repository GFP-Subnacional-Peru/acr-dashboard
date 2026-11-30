"""Inferencia por ventana deslizante con mezcla de Hann.

    p(x) = Σ_t w_t(x)·p_t(x) / Σ_t w_t(x),   w(u, v) = sin²(π(u + ½)/L) · sin²(π(v + ½)/L)

En el borde de cada ventana la red ve menos contexto y el relleno de las convoluciones
inventa valores; la ventana de Hann pesa casi cero ahí, así que las costuras entre parches
desaparecen sin promediar a ciegas.
"""
from __future__ import annotations

import numpy as np
import torch

from src.models.segmentation_net import cargar
from src.preprocessing.cloud_and_indices import normalizar


def hann2d(lado: int) -> np.ndarray:
    h = np.sin(np.pi * (np.arange(lado) + 0.5) / lado) ** 2
    return np.outer(h, h).astype("float32")


def posiciones(n: int, lado: int, paso: int) -> list[int]:
    if n <= lado:
        return [0]
    p = list(range(0, n - lado + 1, paso))
    if p[-1] != n - lado:
        p.append(n - lado)
    return p


class Segmentador:
    def __init__(self, ruta: str, dispositivo: str | None = None, lado: int = 256, solape: int = 64, lote: int = 8):
        self.dispositivo = dispositivo or ("cuda" if torch.cuda.is_available() else "cpu")
        self.red, self.ckpt = cargar(ruta, self.dispositivo)
        self.stats = self.ckpt["estadisticas"]
        self.lado, self.solape, self.lote = lado, solape, lote
        self.peso = hann2d(lado)

    @property
    def descripcion(self) -> str:
        m = self.ckpt["modelo"]
        mv = self.ckpt.get("metricas_val", {})
        return f"{m['arquitectura']}-{m['encoder']} (época {self.ckpt.get('epoca')}, mIoU val {mv.get('miou', 0):.2f})"

    def probabilidades(self, pila: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """pila: (C, H, W) en reflectancia e índices crudos. Devuelve (p [K, H, W], válido [H, W])."""
        z, valido = normalizar(pila, self.stats)
        _, alto, ancho = z.shape
        m = self.solape
        pad_y = max(m, (self.lado - alto + 1) // 2 + m)
        pad_x = max(m, (self.lado - ancho + 1) // 2 + m)
        zp = np.pad(z, ((0, 0), (pad_y, pad_y), (pad_x, pad_x)), mode="reflect")
        _, ap, anp = zp.shape
        k = self.ckpt["modelo"]["clases"]
        acum = np.zeros((k, ap, anp), "float32")
        pesos = np.zeros((ap, anp), "float32")
        paso = self.lado - self.solape
        ventanas = [(y, x) for y in posiciones(ap, self.lado, paso) for x in posiciones(anp, self.lado, paso)]
        with torch.no_grad():
            for i in range(0, len(ventanas), self.lote):
                grupo = ventanas[i:i + self.lote]
                x = torch.from_numpy(np.stack([zp[:, y:y + self.lado, x0:x0 + self.lado] for y, x0 in grupo]))
                p = torch.softmax(self.red(x.to(self.dispositivo)), dim=1).cpu().numpy()
                for (y, x0), pi in zip(grupo, p):
                    acum[:, y:y + self.lado, x0:x0 + self.lado] += pi * self.peso
                    pesos[y:y + self.lado, x0:x0 + self.lado] += self.peso
        prob = acum / np.maximum(pesos, 1e-8)
        return prob[:, pad_y:pad_y + alto, pad_x:pad_x + ancho], valido
