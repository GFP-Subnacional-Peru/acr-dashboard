"""Par T1/T2 con la misma regla del visor Java (ParSentinel).

Antes: escenas entre 75 y 8 días previos a la detección. Después: desde el día de la
detección hasta 25 días más. Solo Sentinel-2 L2A con nubosidad de escena ≤ 30 %; gana la
menos nubosa y, a igualdad, la más cercana a la fecha. Así la IA mira el mismo par que
el especialista tiene en pantalla.
"""
from __future__ import annotations

import datetime as dt

from src.data import escenas

MAX_NUBES = 30.0
ANTES_DESDE, ANTES_HASTA, DESPUES_HASTA = 75, 8, 25


def _buscar(lon: float, lat: float, desde: dt.date, hasta: dt.date, fuente: str) -> list:
    busq = escenas.catalogo(fuente).search(
        collections=[escenas.COLECCION], intersects={"type": "Point", "coordinates": [lon, lat]},
        datetime=f"{desde}T00:00:00Z/{hasta}T23:59:59Z", query={"eo:cloud_cover": {"lte": MAX_NUBES}},
        max_items=40)
    return list(busq.items())


def _elegir(items, det: dt.date, anterior: bool):
    validos = []
    for it in items:
        f = escenas.fecha(it)
        delta = (det - f).days
        if (anterior and delta >= ANTES_HASTA) or (not anterior and delta <= 0):
            validos.append((it.properties.get("eo:cloud_cover", 100.0), abs(delta), it))
    return min(validos, key=lambda t: (t[0], t[1]))[2] if validos else None


def elegir(lon: float, lat: float, det: dt.date, fuente: str = "es"):
    antes = _elegir(_buscar(lon, lat, det - dt.timedelta(days=ANTES_DESDE),
                            det - dt.timedelta(days=ANTES_HASTA), fuente), det, True)
    despues = _elegir(_buscar(lon, lat, det, det + dt.timedelta(days=DESPUES_HASTA), fuente), det, False)
    return antes, despues


def fuente_de(item_id: str) -> str:
    """Planetary Computer nombra S2X_MSIL2A_…; Earth Search, S2X_18MXA_AAAAMMDD_N_L2A."""
    return "pc" if "_MSIL2A_" in item_id else "es"
