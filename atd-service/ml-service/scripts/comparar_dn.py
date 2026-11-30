"""Compara los DN crudos de la misma escena en Earth Search y en Planetary Computer.

Si Earth Search ya restó el BOA_ADD_OFFSET, sus DN serán 1000 menores que los de
Planetary Computer en los mismos píxeles.

    python scripts/comparar_dn.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from rasterio.enums import Resampling

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import escenas  # noqa: E402

ES_ID = "S2C_18MXA_20260812_0_L2A"
PC_ID = "S2C_MSIL2A_20260812T151721_R125_T18MXA_20260812T212014"


def principal() -> None:
    rej = escenas.Rejilla.centrada(-73.50, -3.80, 256, 10.0)
    es = escenas.item_por_id(ES_ID, "es")
    pc = escenas.firmar(escenas.item_por_id(PC_ID, "pc"), "pc")
    for banda in ("B04", "B08", "B11"):
        rs = Resampling.nearest if banda != "B11" else Resampling.bilinear
        a = escenas.leer_activo(es.assets[escenas.clave(es, banda)].href, rej, rs).astype(float)
        b = escenas.leer_activo(pc.assets[escenas.clave(pc, banda)].href, rej, rs).astype(float)
        ok = (a > 0) & (b > 0)
        d = (b - a)[ok]
        print(f"{banda}: ES mediana={np.median(a[ok]):.0f}  PC mediana={np.median(b[ok]):.0f}  "
              f"PC-ES mediana={np.median(d):.0f} (p5={np.percentile(d, 5):.0f}, p95={np.percentile(d, 95):.0f})")


if __name__ == "__main__":
    principal()
