"""Red de segmentación semántica (segmentation-models-pytorch).

U-Net (Ronneberger et al. 2015), LinkNet (Chaurasia y Culurciello 2017) o DeepLabV3+
(Chen et al. 2018) con encoder ResNet o EfficientNet. Con pesos ImageNet y más de 3
canales, smp replica los filtros RGB de la primera convolución en ciclo y los reescala por
3/C, de modo que la activación inicial conserva su escala.
"""
from __future__ import annotations

import segmentation_models_pytorch as smp
import torch

ARQUITECTURAS = {
    "unet": smp.Unet,
    "linknet": smp.Linknet,
    "deeplabv3plus": smp.DeepLabV3Plus,
}


def construir(arquitectura: str = "Unet", encoder: str = "resnet34", canales: int = 11,
              clases: int = 4, pesos_encoder: str | None = "imagenet") -> torch.nn.Module:
    clave = arquitectura.lower().replace("-", "").replace("_", "")
    if clave not in ARQUITECTURAS:
        raise ValueError(f"Arquitectura {arquitectura} no soportada: {', '.join(ARQUITECTURAS)}")
    pesos = None if pesos_encoder in (None, "", "ninguno", "none") else pesos_encoder
    return ARQUITECTURAS[clave](encoder_name=encoder, encoder_weights=pesos,
                                in_channels=canales, classes=clases)


def cargar(ruta: str, dispositivo: str = "cpu") -> tuple[torch.nn.Module, dict]:
    ckpt = torch.load(ruta, map_location=dispositivo, weights_only=False)
    m = ckpt["modelo"]
    red = construir(m["arquitectura"], m["encoder"], m["canales"], m["clases"], None)
    red.load_state_dict(ckpt["pesos"])
    red.eval().to(dispositivo)
    return red, ckpt
