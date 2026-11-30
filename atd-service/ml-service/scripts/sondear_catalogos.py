"""Muestra cómo declara cada catálogo la escala, el offset y la línea base de una escena
reciente sobre la caja de Loreto. Sirve para comprobar la conversión DN → reflectancia.

    python scripts/sondear_catalogos.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config  # noqa: E402
from src.data import escenas  # noqa: E402


def principal() -> None:
    cfg = config.cargar()
    bbox = cfg["aoi"]["bbox"]
    for fuente in ("es", "pc"):
        items = escenas.buscar(fuente, bbox, "2026-07-01", "2026-09-30", 60, limite=40)
        print(f"\n== {fuente}: {len(items)} escenas con nubes < 60 %")
        for it in items[:6]:
            print(f"  {it.id}  nubes={it.properties.get('eo:cloud_cover'):.1f}  baldosa={escenas.baldosa(it)}")
        if not items:
            continue
        it = items[0]
        props = {k: v for k, v in it.properties.items()
                 if "baseline" in k or "boa" in k or k.startswith("s2:processing")}
        print("  propiedades:", json.dumps(props))
        k = escenas.clave(it, "B04")
        print("  raster:bands B04:", json.dumps(it.assets[k].extra_fields.get("raster:bands")))
        print("  escala/offset aplicados:", escenas.escala_offset(it, "B04"))
        print("  activos:", ", ".join(sorted(it.assets)[:30]))


if __name__ == "__main__":
    principal()
