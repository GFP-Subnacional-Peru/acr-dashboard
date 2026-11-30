"""Motor IA de alertas tempranas (servicio ia-engine).

    uvicorn app.main:app --host 0.0.0.0 --port 8000

POST /api/v1/classify-alert        sugerencia de clase, causa y confianza para una alerta
POST /api/v1/detect-independent    lanza la búsqueda de candidatas propias (trabajo en cola)
GET  /api/v1/detect-independent/{id}
GET  /salud

Si ATD_IA_TOKEN está definido, toda llamada a /api/v1 debe traer la cabecera
X-ATD-IA-Token con ese valor (el visor Java la manda; el navegador nunca habla con este servicio).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from shapely.geometry import box

from app.esquemas import SolicitudClasificar, SolicitudDetectar, Sugerencia, Trabajo
from src import config
from src.inference import deteccion, sugerencia

CFG = config.cargar(os.environ.get("ATD_IA_CONFIG") or None)
RUTA_MODELO = config.ruta(os.environ.get("ATD_IA_MODELO", CFG["entrenamiento"]["checkpoint"]))
RUTA_CALIBRADOR = config.ruta(os.environ.get("ATD_IA_CALIBRADOR", "models/fusion.joblib"))
TRABAJOS = config.carpeta("data/alerts/trabajos")

app = FastAPI(title="Motor IA de alertas · GFP Subnacional", version="1.0.0")
_estado: dict = {"segmentador": None, "calibrador": None}
_trabajos: dict[str, Trabajo] = {}
_cerrojo = threading.Lock()
_cola = ThreadPoolExecutor(max_workers=1, thread_name_prefix="deteccion")


def _cargar_modelos() -> None:
    if RUTA_MODELO.exists():
        from src.inference.predictor import Segmentador

        _estado["segmentador"] = Segmentador(str(RUTA_MODELO), lado=CFG["inferencia"]["lado"],
                                             solape=CFG["inferencia"]["solape"])
    _estado["calibrador"] = sugerencia.cargar_calibrador(RUTA_CALIBRADOR)


@app.on_event("startup")
def _inicio() -> None:
    _cargar_modelos()
    for f in TRABAJOS.glob("*.json"):
        try:
            t = Trabajo(**json.loads(f.read_text(encoding="utf-8")))
            if t.estado in ("en_cola", "procesando"):
                t.estado, t.mensaje = "error", "El servicio se reinició antes de terminar"
            _trabajos[t.id] = t
        except (ValueError, OSError):
            continue


def token(x_atd_ia_token: str | None = Header(default=None)) -> None:
    esperado = os.environ.get("ATD_IA_TOKEN")
    if esperado and x_atd_ia_token != esperado:
        raise HTTPException(status_code=401, detail="Token del motor IA inválido")


def _ahora() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


@app.get("/salud")
def salud() -> dict:
    seg = _estado["segmentador"]
    return {"estado": "ok", "segmentacion": seg.descripcion if seg else None,
            "calibrador": _estado["calibrador"] is not None, "trabajos": len(_trabajos), "hora": _ahora()}


def _id_desde_url(url: str | None) -> str | None:
    return url.rstrip("/").split("/")[-1] if url else None


@app.post("/api/v1/classify-alert", response_model=Sugerencia, dependencies=[Depends(token)])
def clasificar(sol: SolicitudClasificar) -> Sugerencia:
    try:
        geom = sugerencia.geometria(sol.geometria)
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        raise HTTPException(status_code=422, detail=f"Geometría inválida: {e}") from e
    antes = sol.escena_antes or _id_desde_url(sol.url_antes)
    despues = sol.escena_despues or _id_desde_url(sol.url_despues)
    try:
        r = sugerencia.analizar(geom, antes, despues, sol.fecha_deteccion, CFG,
                                _estado["segmentador"], _estado["calibrador"])
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return Sugerencia(codigo=sol.codigo, generado=_ahora(), **r)


def _guardar(t: Trabajo) -> None:
    (TRABAJOS / f"{t.id}.json").write_text(t.model_dump_json(), encoding="utf-8")


def _correr(t: Trabajo, geom, t1: tuple[str, str], t2: tuple[str, str], sol: SolicitudDetectar) -> None:
    def avance(frac: float, msg: str) -> None:
        with _cerrojo:
            t.avance, t.mensaje = round(frac, 3), msg

    try:
        with _cerrojo:
            t.estado = "procesando"
        r = deteccion.detectar(geom, t1, t2, CFG, _estado["segmentador"], sol.usar_sentinel1, sol.max_fechas, avance)
        for f in r["features"]:
            f["properties"]["acr_codigo"] = sol.acr_codigo
        with _cerrojo:
            t.estado, t.resultado, t.mensaje = "listo", r, f"{len(r['features'])} candidatas"
    except Exception as e:  # noqa: BLE001 - el error queda en el trabajo para el cliente
        with _cerrojo:
            t.estado, t.mensaje = "error", f"{e.__class__.__name__}: {e}"
    finally:
        t.terminado = _ahora()
        _guardar(t)


def _un_anio_antes(d: dt.date) -> dt.date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)


@app.post("/api/v1/detect-independent", response_model=Trabajo, status_code=202, dependencies=[Depends(token)])
def detectar(sol: SolicitudDetectar) -> Trabajo:
    if _estado["segmentador"] is None:
        raise HTTPException(status_code=503, detail="No hay red de segmentación entrenada en models/checkpoints")
    if sol.geometria:
        geom = sugerencia.geometria(sol.geometria)
    elif sol.bbox and len(sol.bbox) == 4:
        geom = box(*sol.bbox)
    else:
        raise HTTPException(status_code=422, detail="Falta geometria o bbox")
    if sol.t2_hasta < sol.t2_desde:
        raise HTTPException(status_code=422, detail="t2_hasta es anterior a t2_desde")
    t1 = (str(sol.t1_desde or _un_anio_antes(sol.t2_desde)), str(sol.t1_hasta or _un_anio_antes(sol.t2_hasta)))
    t2 = (str(sol.t2_desde), str(sol.t2_hasta))
    t = Trabajo(id=uuid.uuid4().hex[:12], estado="en_cola", acr_codigo=sol.acr_codigo, creado=_ahora(),
                mensaje=f"T1 {t1[0]}…{t1[1]} · T2 {t2[0]}…{t2[1]}")
    with _cerrojo:
        _trabajos[t.id] = t
    _guardar(t)
    _cola.submit(_correr, t, geom, t1, t2, sol)
    return t


@app.get("/api/v1/detect-independent/{trabajo_id}", response_model=Trabajo, dependencies=[Depends(token)])
def estado_trabajo(trabajo_id: str) -> Trabajo:
    t = _trabajos.get(trabajo_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Trabajo no encontrado")
    return t


@app.post("/api/v1/recargar-modelos", dependencies=[Depends(token)])
def recargar() -> dict:
    _cargar_modelos()
    return salud()
