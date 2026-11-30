"""Contratos JSON del motor IA. El cliente Java (pe.gfp.atd.ia.MotorIa) usa estos nombres."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, Field


class SolicitudClasificar(BaseModel):
    codigo: str | None = Field(None, description="Código ATD de la alerta, p. ej. LOR-2026-0734")
    geometria: dict = Field(..., description="Polígono GeoJSON en EPSG:4326")
    escena_antes: str | None = Field(None, description="ID STAC de la escena T1 (Earth Search o Planetary Computer)")
    escena_despues: str | None = Field(None, description="ID STAC de la escena T2")
    url_antes: str | None = Field(None, description="URL del ítem STAC T1, alternativa al ID")
    url_despues: str | None = Field(None, description="URL del ítem STAC T2, alternativa al ID")
    fecha_deteccion: dt.date | None = Field(None, description="Si no hay escenas, armo el par como el visor")


class Sugerencia(BaseModel):
    codigo: str | None = None
    clase: str
    causa_probable: str | None = None
    causa_id: int | None = None
    confianza: float
    nivel: str
    prob_perdida: float | None = None
    probabilidades: dict[str, float] = {}
    rasgos: dict[str, float] = {}
    evidencias: dict = {}
    escenas: dict = {}
    modelo: dict = {}
    calibrado: bool = False
    advertencias: list[str] = []
    generado: str


class SolicitudDetectar(BaseModel):
    acr_codigo: str | None = Field(None, description="Solo para rotular el trabajo")
    geometria: dict | None = Field(None, description="Polígono del ACR en EPSG:4326")
    bbox: list[float] | None = Field(None, description="Alternativa: oeste, sur, este, norte")
    t2_desde: dt.date
    t2_hasta: dt.date
    t1_desde: dt.date | None = Field(None, description="Por defecto, las mismas fechas un año antes")
    t1_hasta: dt.date | None = None
    usar_sentinel1: bool = False
    max_fechas: int = Field(4, ge=1, le=8)


class Trabajo(BaseModel):
    id: str
    estado: str
    avance: float = 0.0
    mensaje: str = ""
    acr_codigo: str | None = None
    creado: str
    terminado: str | None = None
    resultado: dict | None = None
