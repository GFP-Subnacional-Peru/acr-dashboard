"""Configuración del motor: un YAML con rutas relativas a ml-service/."""
from __future__ import annotations

from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[1]
CONFIG_POR_DEFECTO = RAIZ / "configs" / "loreto_config.yaml"


def cargar(ruta: str | Path | None = None) -> dict:
    ruta = Path(ruta) if ruta else CONFIG_POR_DEFECTO
    with open(ruta, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_ruta"] = str(ruta)
    return cfg


def ruta(relativa: str | Path) -> Path:
    """Ruta absoluta dentro de ml-service/, creando la carpeta padre."""
    p = Path(relativa)
    p = p if p.is_absolute() else RAIZ / p
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def carpeta(relativa: str | Path) -> Path:
    p = Path(relativa)
    p = p if p.is_absolute() else RAIZ / p
    p.mkdir(parents=True, exist_ok=True)
    return p


def nombres_canales(cfg: dict) -> list[str]:
    return list(cfg["bandas"]["orden"]) + list(cfg["indices"])
