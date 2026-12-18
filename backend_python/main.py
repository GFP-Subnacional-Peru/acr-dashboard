"""
API FastAPI + servidor web del Dashboard ACR (reemplazo R Shiny).
Ejecutar: uvicorn main:app --reload --port 8000
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

_BACKEND_ROOT = Path(__file__).resolve().parent
_PROJECT_ROOT = _BACKEND_ROOT.parent
_FRONTEND_DIR = _PROJECT_ROOT / "frontend"
_WWW_MAPAS = _PROJECT_ROOT / "www" / "mapas"
if not _WWW_MAPAS.exists():
    _WWW_MAPAS = _PROJECT_ROOT / "mapas"

if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

import pandas as pd
from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from core.serializers import dataframe_to_records
from services.centroides_stats_service import graficos_desde_centroides, kpis_desde_centroides
from services.region_insights_service import region_insights
from services.atd_reportes_service import cargar_catalogo_atd, resolver_archivo_atd
from services.dashboard_service import datos_para_graficos
from services.decretos_service import obtener_info_decreto
from core.rds_bridge import load_centroides_deforestacion
from services.deforestacion_service import filtrar_centroides, resumen_centroides_por_region
from services.deforestacion_vectors_service import (
    ALL_VECTOR_CODIGOS,
    ATD_ROOT,
    CODIGO_SLUGS,
    LORETO_CODIGOS,
    VECTOR_DEPTOS,
    _merge_kpis,
    causas_antropicas_desde_acumulado,
    graficos_desde_acumulado,
    kpis_desde_acumulado,
    load_acumulado_vectors_json,
    loreto_en_alcance,
    serie_anual_desde_acumulado,
    tabla_acrs_desde_acumulado,
    variacion_desde_acumulado,
    vectors_en_alcance,
    warmup_acumulado_cache,
)
from services.escena_service import EscenaNoDisponible, obtener_escena
from services.estadisticas_service import estadisticas_a_catalogo
from services.filtros_config import ACR_OPCIONES_POR_DEPTO
from services.filtros_service import (
    get_estadisticas,
    obtener_causas_filtradas,
    obtener_datos_filtrados,
)
from services.kpis_service import generar_resumen_kpis
from services.shapefile_export import geojson_path_a_zip
from services.geometrias_service import build_map_layers
from services.temporal_service import calcular_variacion_anual, serie_temporal
from services.tendencias_service import analizar_tendencias

_APP_STATE: dict[str, Any] = {}


def _get_centroides_cached() -> pd.DataFrame:
    """Carga diferida: el servidor abre al instante; el mapa carga en segundo plano."""
    if _APP_STATE.get("_centroides_loaded"):
        return _APP_STATE.get("centroides", pd.DataFrame())
    print("Cargando puntos del mapa (puede tardar unos segundos)...", flush=True)
    centroides = load_centroides_deforestacion()
    _APP_STATE["centroides"] = centroides
    _APP_STATE["deforestacion_rows"] = len(centroides)
    _APP_STATE["centroides_resumen"] = resumen_centroides_por_region(centroides)
    _APP_STATE["_centroides_loaded"] = True
    print(f"Mapa listo: {len(centroides)} puntos.", flush=True)
    return centroides


def _loreto_acrs_seleccionados(acrs: list[str] | None) -> list[str]:
    if not acrs:
        return []
    return [c for c in acrs if c in LORETO_CODIGOS]


def _vector_acrs_seleccionados(acrs: list[str] | None, departamento: str) -> list[str] | None:
    if not acrs:
        return None
    if departamento in VECTOR_DEPTOS:
        from services.deforestacion_vectors_service import DEPT_CODES

        allowed = DEPT_CODES[departamento]
        sel = [c for c in acrs if c in allowed]
        return sel or None
    if departamento == "todos":
        sel = [c for c in acrs if c in ALL_VECTOR_CODIGOS]
        return sel or None
    return None


def _request_fully_covered_by_vectors(
    departamento: str,
    acr_filtros: list[str] | None,
) -> bool:
    """True si KPIs/gráficos no necesitan CSV de centroides (solo vectores)."""
    if departamento in VECTOR_DEPTOS:
        return True
    if departamento == "todos":
        if not acr_filtros:
            return True
        return all(c in ALL_VECTOR_CODIGOS for c in acr_filtros)
    return False


def _centroides_excluyendo_vectores(
    centroides_df: pd.DataFrame,
    departamento: str,
    ambito: str,
    acr_filtros: list[str] | None,
    anno_desde: int | None,
    anno_hasta: int | None,
) -> pd.DataFrame:
    """Centroides solo para códigos sin vectores GDB (fallback)."""
    if departamento in VECTOR_DEPTOS:
        return pd.DataFrame()
    otros = [c for c in (acr_filtros or []) if c not in ALL_VECTOR_CODIGOS]
    if departamento == "todos" and acr_filtros and not otros:
        return pd.DataFrame()
    filtros = otros if acr_filtros else acr_filtros
    df = filtrar_centroides(
        centroides_df, departamento, ambito, filtros, anno_desde=anno_desde, anno_hasta=anno_hasta
    )
    if df.empty:
        return df
    return df[~df["codigo"].isin(ALL_VECTOR_CODIGOS)]


def _kpis_combinados(
    centroides_df: pd.DataFrame,
    departamento: str,
    ambito: str,
    acr_filtros: list[str] | None,
    anno_desde: int | None,
    anno_hasta: int | None,
) -> dict | None:
    vec_k = None
    if vectors_en_alcance(departamento, acr_filtros):
        depto_vec = departamento if departamento in VECTOR_DEPTOS else "todos"
        sel = _vector_acrs_seleccionados(acr_filtros, depto_vec)
        vec_k = kpis_desde_acumulado(
            depto_vec, ambito, sel, anno_desde=anno_desde, anno_hasta=anno_hasta
        )

    otros_k = None
    df = _centroides_excluyendo_vectores(
        centroides_df, departamento, ambito, acr_filtros, anno_desde, anno_hasta
    )
    if not df.empty:
        otros_k = kpis_desde_centroides(
            df, departamento if departamento != "todos" else "todos", ambito, None,
            anno_desde=anno_desde, anno_hasta=anno_hasta,
        )

    if vec_k and otros_k:
        return _merge_kpis(vec_k, otros_k)
    return vec_k or otros_k


def _graficos_combinados(
    centroides_df: pd.DataFrame,
    departamento: str,
    ambito: str | None,
    acr_filtros: list[str] | None,
    anno_desde: int | None,
    anno_hasta: int | None,
) -> dict | None:
    amb = ambito or "acr"
    acrs = acr_filtros or []

    g_vec = None
    if vectors_en_alcance(departamento, acr_filtros):
        depto_vec = departamento if departamento in VECTOR_DEPTOS else "todos"
        sel = _vector_acrs_seleccionados(acrs, depto_vec)
        if not acrs or sel:
            g_vec = graficos_desde_acumulado(
                depto_vec, amb, sel, anno_desde=anno_desde, anno_hasta=anno_hasta
            )

    g_otros = None
    df = _centroides_excluyendo_vectores(
        centroides_df, departamento, amb, acr_filtros, anno_desde, anno_hasta
    )
    if not df.empty:
        g_otros = graficos_desde_centroides(
            df, departamento if departamento != "todos" else "todos", amb, None,
            anno_desde=anno_desde, anno_hasta=anno_hasta,
        )

    if g_vec and not g_otros:
        return g_vec
    if g_otros and not g_vec:
        return g_otros
    if g_vec and g_otros:
        if len(acrs) == 1:
            return g_vec
        if g_vec.get("modo") == "comparativa" and g_otros.get("modo") == "comparativa":
            merged = dict(g_vec)
            merged["comparativa"] = (g_vec.get("comparativa") or []) + (g_otros.get("comparativa") or [])
            merged["modo"] = "comparativa"
            return merged
        return g_vec
    return None


def _centroides_excluyendo_loreto(
    centroides_df: pd.DataFrame,
    departamento: str,
    ambito: str,
    acr_filtros: list[str] | None,
    anno_desde: int | None,
    anno_hasta: int | None,
) -> pd.DataFrame:
    """Compatibilidad: delega a exclusión de todos los deptos con vectores."""
    return _centroides_excluyendo_vectores(
        centroides_df, departamento, ambito, acr_filtros, anno_desde, anno_hasta
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Iniciando dashboard...", flush=True)
    est = get_estadisticas()
    _APP_STATE["estadisticas"] = est
    _APP_STATE["catalogo"] = estadisticas_a_catalogo(est)
    _APP_STATE["centroides"] = pd.DataFrame()
    _APP_STATE["_centroides_loaded"] = False
    geo_dir = _PROJECT_ROOT / "data" / "cache" / "geojson"
    if not (geo_dir / "acr_all.geojson").exists():
        print(
            "AVISO: faltan poligonos del mapa. Ejecute exportar_datos.bat (paso 2 GeoJSON).",
            flush=True,
        )
    print("Servidor listo. Abra: http://127.0.0.1:8000", flush=True)

    def _warmup_vectors() -> None:
        try:
            warmup_acumulado_cache(ambito="ambos")
            print("Cache props ACR+ZI listo", flush=True)
            # Vista inicial del mapa (mismos parámetros que envía map.js)
            load_acumulado_vectors_json("todos", "ambos", None, 2015, 2025, 12000)
            print("Cache vectores vista inicial listo", flush=True)
        except Exception as exc:  # noqa: BLE001 — no tumbar el arranque
            print(f"Warmup vectores ACR falló: {exc}", flush=True)

    threading.Thread(target=_warmup_vectors, daemon=True, name="warmup-acr-geojson").start()
    yield
    _APP_STATE.clear()


app = FastAPI(
    title="Dashboard ACRs - Monitoreo de Deforestación",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(GZipMiddleware, minimum_size=2048)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def no_cache_frontend(request, call_next):
    """Evita cache viejo y permite embeber el portal en GFP WordPress."""
    response = await call_next(request)
    path = request.url.path or ""
    if path.endswith((".js", ".css")) and request.query_params.get("v"):
        # El HTML cambia ?v= en cada versión → el navegador puede guardarlo sin riesgo
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path == "/" or path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    # GFP embebe el dashboard en iframe en /dashboard/
    response.headers["Content-Security-Policy"] = (
        "frame-ancestors 'self' https://www.gfpsubnacional.pe https://gfpsubnacional.pe"
    )
    # Compat: no bloquear iframe con X-Frame-Options
    if "x-frame-options" in response.headers:
        del response.headers["x-frame-options"]
    return response


# --- API ---

@app.get("/api/health")
def health() -> dict[str, Any]:
    """Respuesta rápida para Render (cold start); no carga el CSV pesado aquí."""
    cache_csv = _PROJECT_ROOT / "data" / "cache" / "centroides_deforestacion.csv"
    geo_dir = _PROJECT_ROOT / "data" / "cache" / "geojson"
    loaded = _APP_STATE.get("_centroides_loaded", False)
    n = len(_APP_STATE.get("centroides", pd.DataFrame()))
    return {
        "status": "ok",
        "centroides_mapa": n,
        "mapa_listo": cache_csv.exists() and cache_csv.stat().st_size > 100,
        "geojson_ready": (geo_dir / "acr_all.geojson").exists(),
        "centroides_cargados": loaded,
        "cache_csv": str(cache_csv),
    }


@app.get("/api/filtros/opciones-acr")
def opciones_acr(departamento: str = Query("todos")) -> dict:
    return {"departamento": departamento, "grupos": ACR_OPCIONES_POR_DEPTO.get(departamento, ACR_OPCIONES_POR_DEPTO["todos"])}


@app.get("/api/metadata/acrs")
def listar_acrs(
    departamento: str = Query("todos"),
    tipo: str = Query("acr"),
    acr: list[str] | None = Query(None),
    anno_desde: int | None = Query(None, ge=2001, le=2030),
    anno_hasta: int | None = Query(None, ge=2001, le=2030),
) -> dict:
    ambito = "acr" if tipo == "acr" else ("zi" if tipo == "zi" else "ambos")
    # Preferir GeoJSON acumulado con período (misma fuente que KPIs/gráficos)
    if vectors_en_alcance(departamento, acr):
        depto_vec = departamento if departamento in VECTOR_DEPTOS else "todos"
        sel = _vector_acrs_seleccionados(acr, depto_vec) if acr else None
        rows = tabla_acrs_desde_acumulado(
            depto_vec,
            ambito,
            sel,
            anno_desde=anno_desde,
            anno_hasta=anno_hasta,
        )
        if rows is not None:
            return {
                "departamento": departamento,
                "tipo": tipo,
                "count": len(rows),
                "source": "MonitoreoDeforestacionAcumulado",
                "anno_desde": anno_desde,
                "anno_hasta": anno_hasta,
                "data": rows,
            }
    est = _APP_STATE["estadisticas"]
    df = obtener_datos_filtrados(est, filtros=acr, departamento=departamento, tipo=tipo)  # type: ignore
    return {"departamento": departamento, "tipo": tipo, "count": len(df), "data": dataframe_to_records(df)}


@app.get("/api/categorias")
def categorias_consolidadas() -> dict:
    est = _APP_STATE["estadisticas"]
    return {
        "acr": dataframe_to_records(obtener_datos_filtrados(est, departamento="todos", tipo="acr")),
        "zi": dataframe_to_records(obtener_datos_filtrados(est, departamento="todos", tipo="zi")),
    }


@app.get("/api/causas")
def causas_endpoint(
    departamento: str = Query("todos"),
    ambito: str = Query("acr"),
    acr: list[str] | None = Query(None),
    anno_desde: int | None = Query(None, ge=2001, le=2030),
    anno_hasta: int | None = Query(None, ge=2001, le=2030),
) -> dict:
    # Preferir causas desde GeoJSON GDB (md_causa) cuando hay vectores
    if vectors_en_alcance(departamento, acr):
        depto_vec = departamento if departamento in VECTOR_DEPTOS else "todos"
        sel = _vector_acrs_seleccionados(acr, depto_vec) if acr else None
        rows = causas_antropicas_desde_acumulado(
            depto_vec, ambito, sel, anno_desde=anno_desde, anno_hasta=anno_hasta
        )
        if rows is not None:
            return {
                "departamento": departamento,
                "ambito": ambito,
                "filtros": acr or [],
                "source": "MonitoreoDeforestacionAcumulado",
                "data": rows,
            }
    est = _APP_STATE["estadisticas"]
    df = obtener_causas_filtradas(est, filtros=acr, departamento=departamento, ambito=ambito)  # type: ignore
    records = dataframe_to_records(df)
    records = sorted(records, key=lambda r: float(r.get("Area_Ha") or 0), reverse=True)
    return {
        "departamento": departamento,
        "ambito": ambito,
        "filtros": acr or [],
        "source": "estadisticas",
        "data": records,
    }


@app.get("/api/kpis")
def kpis_endpoint(
    departamento: str = Query("todos"),
    ambito: str = Query("acr"),
    acr: list[str] | None = Query(None),
    anno_desde: int | None = Query(None, ge=2001, le=2030),
    anno_hasta: int | None = Query(None, ge=2001, le=2030),
) -> dict:
    try:
        est = _APP_STATE["estadisticas"]
        # Fast path: no cargar CSV de centroides si el filtro está cubierto por GeoJSON
        if _request_fully_covered_by_vectors(departamento, acr):
            cent = pd.DataFrame()
        else:
            cent = _get_centroides_cached()
        kpis = _kpis_combinados(
            cent, departamento, ambito, acr, anno_desde=anno_desde, anno_hasta=anno_hasta
        )
        if kpis is None and not cent.empty:
            kpis = kpis_desde_centroides(
                cent, departamento, ambito, acr, anno_desde=anno_desde, anno_hasta=anno_hasta
            )
        if kpis is None:
            kpis = generar_resumen_kpis(est, filtros=acr, depto=departamento, ambito=ambito)
        variacion = None
        if vectors_en_alcance(departamento, acr):
            depto_vec = departamento if departamento in VECTOR_DEPTOS else "todos"
            variacion = variacion_desde_acumulado(
                depto_vec,
                ambito or "acr",
                _vector_acrs_seleccionados(acr, depto_vec),
                anno_hasta=anno_hasta,
            )
        kpis["variacion_anual"] = variacion or calcular_variacion_anual(acr, departamento)
        ambito_eff = ambito if ambito else "acr"
        kpis["porcentaje_antropico_kpi"] = kpis.get("pct_antropico", 0)
        kpis["texto_ambito_kpi"] = (
            "Origen antrópico" if ambito_eff == "acr"
            else "Zona de influencia" if ambito_eff == "zi"
            else "Total (ACR + ZI)"
        )
        return kpis
    except Exception as exc:  # noqa: BLE001 — no tumbar Render free por OOM parcial
        print(f"KPIs error: {exc}", flush=True)
        return {
            "total_hectareas": 0,
            "total_antropico": 0,
            "total_natural": 0,
            "total_falsa": 0,
            "pct_antropico": 0,
            "pct_natural": 0,
            "pct_falsa": 0,
            "causa_principal": "Datos no disponibles",
            "causa_principal_ha": 0,
            "causa_principal_pct": 0,
            "variacion_anual": {"variacion": 0, "texto": "Reintente en unos segundos", "color": "#f39c12", "icono": "minus"},
            "porcentaje_antropico_kpi": 0,
            "texto_ambito_kpi": "Cargando…",
            "error": str(exc),
        }


@app.get("/api/graficos")
def graficos_endpoint(
    departamento: str = Query("todos"),
    ambito: str = Query(""),
    acr: list[str] | None = Query(None),
    anno_desde: int | None = Query(None, ge=2001, le=2030),
    anno_hasta: int | None = Query(None, ge=2001, le=2030),
) -> dict:
    est = _APP_STATE["estadisticas"]
    amb = ambito if ambito else None
    if _request_fully_covered_by_vectors(departamento, acr):
        cent = pd.DataFrame()
    else:
        cent = _get_centroides_cached()
    graficos = _graficos_combinados(
        cent, departamento, amb, acr, anno_desde=anno_desde, anno_hasta=anno_hasta
    )
    if graficos is None and not cent.empty:
        graficos = graficos_desde_centroides(
            cent, departamento, amb or "acr", acr, anno_desde=anno_desde, anno_hasta=anno_hasta
        )
    if graficos is not None:
        return graficos
    return datos_para_graficos(est, acr, departamento, amb)


@app.get("/api/tendencias")
def tendencias_endpoint(acr: list[str] | None = Query(None)) -> dict:
    return {"serie": serie_temporal(acr)}


@app.get("/api/serie-anual")
def serie_anual_endpoint(
    departamento: str = Query("todos"),
    ambito: str = Query("acr"),
    acr: list[str] | None = Query(None),
    anno_desde: int | None = Query(None, ge=2001, le=2030),
    anno_hasta: int | None = Query(None, ge=2001, le=2030),
) -> dict:
    """Serie anual (total / antrópico / natural) para modales de variación y origen antrópico."""
    depto_vec = departamento if departamento in VECTOR_DEPTOS else "todos"
    sel = None
    if acr:
        sel = [c for c in acr if c in ALL_VECTOR_CODIGOS] or None
    serie = serie_anual_desde_acumulado(
        depto_vec,
        ambito or "acr",
        sel,
        anno_desde=anno_desde,
        anno_hasta=anno_hasta,
    )
    if serie is not None:
        return {"serie": serie, "source": "acumulado"}
    # Fallback: serie temporal agregada (solo total)
    fallback = serie_temporal(acr)
    if anno_desde is not None or anno_hasta is not None:
        lo = anno_desde if anno_desde is not None else 2001
        hi = anno_hasta if anno_hasta is not None else 2025
        fallback = [r for r in fallback if lo <= int(r.get("Anio", 0)) <= hi]
    out = []
    for r in fallback:
        ha = float(r.get("Deforestacion_ha") or 0)
        out.append(
            {
                "Anio": int(r["Anio"]),
                "Deforestacion_ha": ha,
                "Antropico_ha": None,
                "Natural_ha": None,
            }
        )
    return {"serie": out, "source": "temporal"}


@app.get("/api/tendencias/analisis")
def tendencias_analisis(
    tipo_analisis: str = Query("general"),
    acr: list[str] | None = Query(None),
    anio_min: int = Query(2001),
    anio_max: int = Query(2025),
    mostrar_tendencia: bool = Query(True),
    causa: str | None = Query(None),
) -> dict:
    """Equivalente a mod_prediccion.R tras clic en Generar Análisis."""
    return analizar_tendencias(
        tipo_analisis=tipo_analisis,
        acr_seleccion=acr,
        rango_anios=(anio_min, anio_max),
        mostrar_tendencia=mostrar_tendencia,
        causa=causa,
    )


@app.get("/api/map/layers")
def map_layers(
    departamento: str = Query("todos"),
    ambito: str = Query("acr"),
    acr: list[str] | None = Query(None),
) -> dict:
    """Polígonos ACR/ZI con popups enriquecidos — mod_mapa.R."""
    return build_map_layers(departamento, ambito or "acr", acr)


@app.get("/api/decretos/{codigo}")
def decreto_endpoint(codigo: str) -> dict:
    return obtener_info_decreto(codigo)


@app.get("/api/region-insights")
def region_insights_endpoint() -> dict:
    cent = _get_centroides_cached()
    return region_insights(cent)


@app.get("/api/atd/catalogo")
def atd_catalogo_endpoint() -> dict:
    return cargar_catalogo_atd()


@app.get("/api/atd/archivo/{region}/{path:path}")
def atd_archivo_endpoint(region: str, path: str) -> FileResponse:
    archivo = resolver_archivo_atd(region, path)
    if not archivo:
        raise HTTPException(404, "Archivo ATD no encontrado")
    media = "application/pdf" if archivo.suffix.lower() == ".pdf" else "text/html"
    return FileResponse(archivo, media_type=media, filename=archivo.name)


@app.get("/api/deforestacion/vectors")
def deforestacion_vectors_endpoint(
    departamento: str = Query("loreto"),
    ambito: str = Query("acr"),
    acr: list[str] | None = Query(None),
    anno_desde: int | None = Query(None, ge=2001, le=2030),
    anno_hasta: int | None = Query(None, ge=2001, le=2030),
    # limit=0 = sin tope (pesado); el frontend pasa tope práctico en vistas amplias
    limit: int = Query(0, ge=0, le=100000),
) -> dict:
    """Polígonos MonitoreoDeforestacionAcumulado (Loreto, San Martín, Cusco)."""
    lim = limit
    # Vista nacional Ambos sin tope tumba Render free → cupo seguro
    if lim <= 0 and departamento == "todos" and (ambito or "acr") == "ambos" and not acr:
        lim = 12000
    try:
        body = load_acumulado_vectors_json(
            departamento=departamento,
            ambito=ambito or "acr",
            acrs=acr,
            anno_desde=anno_desde,
            anno_hasta=anno_hasta,
            limit=lim,
        )
        return Response(content=body, media_type="application/json")
    except Exception as exc:  # noqa: BLE001
        print(f"Vectores error: {exc}", flush=True)
        return {
            "type": "FeatureCollection",
            "features": [],
            "meta": {
                "source": "MonitoreoDeforestacionAcumulado",
                "available": False,
                "error": str(exc),
                "count": 0,
            },
        }


@app.get("/api/escena")
def escena_endpoint(
    anio: int = Query(..., ge=2001, le=2030),
    west: float = Query(...),
    south: float = Query(...),
    east: float = Query(...),
    north: float = Query(...),
    retro: int = Query(0, ge=0, le=1),
) -> Response:
    """Foto del recorte. retro=1 busca una escena clara de 2005 a 2011."""
    try:
        escena = obtener_escena(anio, west, south, east, north, retro=bool(retro))
    except EscenaNoDisponible as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    anio_foto = escena.fecha[:4] if len(escena.fecha) >= 4 else str(anio)
    return Response(
        content=escena.body,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Escena-Fecha": escena.fecha,
            "X-Escena-Anio": anio_foto,
            "X-Escena-Sensor": escena.sensor,
        },
    )


@app.get("/api/deforestacion/centroides")
def centroides_endpoint(
    departamento: str = Query("todos"),
    ambito: str = Query("acr"),
    acr: list[str] | None = Query(None),
    anno_desde: int | None = Query(None, ge=2001, le=2030),
    anno_hasta: int | None = Query(None, ge=2001, le=2030),
    limit: int = Query(0, ge=0, le=100000),
) -> dict:
    df = _get_centroides_cached()
    if df is None or df.empty:
        return {"count": 0, "returned": 0, "resumen": {}, "data": []}
    filtered = filtrar_centroides(
        df,
        departamento,
        ambito or "acr",
        acr,
        anno_desde=anno_desde,
        anno_hasta=anno_hasta,
    )
    subset = filtered if limit <= 0 else filtered.head(limit)
    return {
        "count": len(df),
        "filtered": len(filtered),
        "returned": len(subset),
        "resumen": _APP_STATE.get("centroides_resumen", {}),
        "data": dataframe_to_records(subset),
    }


@app.get("/api/catalogo/{tabla}")
def catalogo_tabla(tabla: str) -> dict:
    catalogo = _APP_STATE.get("catalogo", {})
    if tabla not in catalogo:
        return {"error": f"Tabla '{tabla}' no encontrada", "disponibles": sorted(catalogo.keys())}
    return {"tabla": tabla, "data": dataframe_to_records(catalogo[tabla])}


# --- Descargas (equivalente downloadHandler en server.R) ---
_MAP_PDF: dict[str, tuple[str, str]] = {
    "aa": ("MAPA_ACR_AA.pdf", "MAPA_ACR_Ampiyacu_Apayacu"),
    "anpch": ("MAPA_ACR_ANPCH.pdf", "MAPA_ACR_Alto_Nanay"),
    "ctt": ("MAPA_ACR_CTT.pdf", "MAPA_ACR_Tamshiyacu_Tahuayo"),
    "mk": ("MAPA_ACR_MK.pdf", "MAPA_ACR_Maijuna_Kichwa"),
    "chq": ("MAPA_CHOQUE_DEF.pdf", "MAPA_ACR_Choquequirao"),
    "chu": ("MAPA_CHUYAPI_ANEXO2.pdf", "MAPA_ACR_Chuyapi_Urusayhua"),
    "qk": ("MAPA_QEROS_ANEXO3.pdf", "MAPA_ACR_Qeros_Kosnipata"),
    "boshumi": ("25NOV17_Mapa_de_deforestación_en_ACR_BOSHUMI_y_su_ZI_A2.pdf", "MAPA_ACR_BOSHUMI"),
    "ce": ("25NOV17_Mapa_de_deforestación_en_ACR_CE_y_su_ZI_A2.pdf", "MAPA_ACR_Cordillera_Escalera"),
}


def _map_pdf_path(filename: str) -> Path | None:
    if not _WWW_MAPAS.exists():
        return None
    direct = _WWW_MAPAS / filename
    if direct.exists():
        return direct
    stem = filename.split(".")[0][:20]
    for candidate in _WWW_MAPAS.glob("*.pdf"):
        if stem in candidate.name or candidate.name.startswith(stem[:12]):
            return candidate
    return None


@app.get("/api/descargas/mapa/{map_id}")
def descargar_mapa_pdf(map_id: str) -> FileResponse:
    entry = _MAP_PDF.get(map_id.lower())
    if not entry:
        raise HTTPException(404, "Mapa no encontrado")
    path = _map_pdf_path(entry[0])
    if not path:
        raise HTTPException(404, "Mapa no disponible en este momento")
    out_name = f"{entry[1]}_{date.today().isoformat()}.pdf"
    return FileResponse(path, media_type="application/pdf", filename=out_name)


_ACR_DOWNLOAD_NAMES = {
    "ACR_AA": "Ampiyacu_Apayacu",
    "ACR_ANPCH": "Alto_Nanay_Pintuyacu_Chambira",
    "ACR_MK": "Maijuna_Kichwa",
    "ACR_CTT": "Tamshiyacu_Tahuayo",
    "ACR_BSM": "Bosques_Shunte_Mishollo",
    "ACR_CE": "Cordillera_Escalera",
    "ACR_CHQ": "Choquequirao",
    "ACR_CHU": "Chuyapi_Urusayhua",
    "ACR_QK": "Qeros_Kosnipata",
}


@app.get("/api/descargas/acr/{code}")
def descargar_datos_acr(code: str) -> FileResponse:
    """Descarga GeoJSON de deforestación acumulada de una ACR."""
    key = code.strip().upper()
    entry = CODIGO_SLUGS.get(key)
    if not entry or not key.startswith("ACR_"):
        raise HTTPException(404, "ACR no encontrada")
    folder, slug = entry
    path = ATD_ROOT / folder / "acumulado" / f"{slug}.geojson"
    if not path.exists():
        raise HTTPException(404, "Datos de la ACR no disponibles")
    nice = _ACR_DOWNLOAD_NAMES.get(key, key)
    out_name = f"deforestacion_{nice}_{date.today().isoformat()}.geojson"
    return FileResponse(
        path,
        media_type="application/geo+json",
        filename=out_name,
    )


@app.get("/api/descargas/acr/{code}/shp")
def descargar_shp_acr(code: str) -> Response:
    """Shapefile (ZIP) de la deforestación acumulada. El GDB de Esri no se genera aquí."""
    key = code.strip().upper()
    entry = CODIGO_SLUGS.get(key)
    if not entry or not key.startswith("ACR_"):
        raise HTTPException(404, "ACR no encontrada")
    folder, slug = entry
    path = ATD_ROOT / folder / "acumulado" / f"{slug}.geojson"
    if not path.exists():
        raise HTTPException(404, "Datos de la ACR no disponibles")
    nice = _ACR_DOWNLOAD_NAMES.get(key, key)
    base = f"deforestacion_{nice}"
    payload = geojson_path_a_zip(path, base)
    fname = f"{base}_{date.today().isoformat()}.zip"
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/descargas/datos")
def descargar_datos_completo() -> StreamingResponse:
    """ZIP con cache CSV/GeoJSON — equivalente a btn_descargar_datos_completo."""
    cache = _PROJECT_ROOT / "data" / "cache"
    buf = io.BytesIO()
    n_files = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if cache.exists():
            for f in cache.rglob("*"):
                if f.is_file():
                    zf.write(f, f.relative_to(cache).as_posix())
                    n_files += 1
        readme = (
            "Dashboard ACR - paquete de datos exportados\n"
            f"Fecha: {date.today().isoformat()}\n"
            "Incluye centroides_deforestacion.csv y geojson/ si fueron generados con exportar_datos.bat\n"
        )
        zf.writestr("LEEME.txt", readme)
    if n_files == 0:
        raise HTTPException(404, "No hay datos en cache. Ejecute exportar_datos.bat primero.")
    buf.seek(0)
    fname = f"ACR_dashboard_datos_{date.today().isoformat()}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


_OPINION_CAUSAS = {
    1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 99,
}
_OPINION_CODIGO = re.compile(r"^[A-Z]{3}-\d{4}-\d{4,6}$")
_opinion_veces: dict[str, list[float]] = {}


def _opinion_muy_seguida(ip: str) -> bool:
    ahora = time.monotonic()
    cola = _opinion_veces.setdefault(ip or "", [])
    viva = [t for t in cola if ahora - t < 600]
    if len(viva) >= 8:
        _opinion_veces[ip or ""] = viva
        return True
    viva.append(ahora)
    _opinion_veces[ip or ""] = viva
    return False


@app.post("/api/monitoreo/opinion")
def opinion_monitoreo(request: Request, cuerpo: dict = Body(...)) -> dict:
    """Reenvía la opinión al servicio de alertas. No cambia la causa de la alerta."""
    if str(cuerpo.get("empresa") or "").strip():
        return {"ok": True}
    if _opinion_muy_seguida(request.client.host if request.client else ""):
        raise HTTPException(429, "Ya enviaste varias opiniones. Espera un momento.")
    codigo = str(cuerpo.get("codigo") or "").strip()
    causa_modelo = str(cuerpo.get("causaModelo") or "").strip()
    nota = str(cuerpo.get("nota") or "").strip()
    try:
        causa_id = int(cuerpo.get("causaId"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Elige otro tipo de causa") from None
    if (codigo != "ejemplo" and not _OPINION_CODIGO.match(codigo)) or causa_id not in _OPINION_CAUSAS:
        raise HTTPException(400, "Elige otro tipo de causa")
    if not causa_modelo or len(causa_modelo) > 60 or len(nota) > 280:
        raise HTTPException(400, "La nota es demasiado larga" if len(nota) > 280 else "Elige otro tipo de causa")
    base = os.getenv("ATD_API_URL", "https://acr-atd.onrender.com").rstrip("/")
    payload = json.dumps({
        "codigo": codigo,
        "causaId": causa_id,
        "causaModelo": causa_modelo,
        "nota": nota,
        "empresa": "",
    }).encode()
    pedido = urllib.request.Request(
        f"{base}/api/atd/opiniones",
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(pedido, timeout=25) as resp:
            bruto = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detalle = exc.read().decode("utf-8", "replace")
        mensaje = "No se pudo registrar la opinión"
        try:
            mensaje = json.loads(detalle).get("error") or mensaje
        except json.JSONDecodeError:
            pass
        raise HTTPException(exc.code if exc.code < 500 else 502, mensaje) from None
    except urllib.error.URLError:
        raise HTTPException(502, "El visor de alertas no respondió. Inténtalo otra vez.") from None
    try:
        return json.loads(bruto)
    except json.JSONDecodeError:
        raise HTTPException(502, "El visor de alertas no respondió.") from None


# --- Portal HTML (antes de mounts estáticos para evitar ambigüedad de rutas) ---
if _FRONTEND_DIR.exists():
    _NO_CACHE_HTML = {
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache",
        "Expires": "0",
    }

    def _html(name: str) -> FileResponse:
        return FileResponse(_FRONTEND_DIR / name, headers=_NO_CACHE_HTML)

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return FileResponse(_FRONTEND_DIR / "index.html")  # evita 404 en logs

    @app.get("/")
    def portal_home(request: Request):
        # GFP WordPress embebe "/" → siempre Inicio (home). El usuario entra al mapa desde ahí.
        _ = request  # referer/iframe ya no redirigen a /mapa
        return _html("home.html")

    @app.get("/mapa")
    def portal_mapa():
        return _html("index.html")

    @app.get("/visor")
    def portal_visor():
        return _html("index.html")

    @app.get("/datos")
    def portal_datos():
        return _html("datos.html")

    @app.get("/panel")
    def portal_panel():
        return RedirectResponse("/mapa?tab=panel", status_code=302)

    @app.get("/productos")
    def portal_productos():
        return _html("productos.html")

    @app.get("/acuerdos")
    def portal_acuerdos():
        return _html("acuerdos_home.html")

    @app.get("/acuerdos/mapa")
    def portal_acuerdos_mapa():
        return _html("acuerdos.html")

    @app.get("/monitoreo")
    def portal_monitoreo():
        # La portada del sistema de alertas vive en su propio servicio, no en este dashboard.
        return RedirectResponse("https://acr-atd.onrender.com/", status_code=302)

    @app.get("/alertas-tempranas", include_in_schema=False)
    def portal_alertas_tempranas():
        # La página pública es la de GFP. El visor queda dentro de ese enlace.
        if os.getenv("RENDER") or not os.getenv("ATD_URL"):
            return RedirectResponse(
                "https://www.gfpsubnacional.pe/sistema-de-alertas-tempranas-de-deforestacion/",
                status_code=302,
            )
        return RedirectResponse(os.environ["ATD_URL"], status_code=302)

    @app.get("/acr/{slug}")
    def portal_acr(slug: str):
        # Validación de slug en el cliente (acr.html / acr.js)
        _ = slug
        return _html("acr.html")
else:

    @app.get("/")
    def index_missing():
        return {
            "mensaje": "Frontend no encontrado. Verifique la carpeta /frontend.",
        }

# --- Archivos estáticos (mapas Shiny www/mapas) ---
_ATD_REPORTES = _PROJECT_ROOT / "www" / "reportes_atd"
if _ATD_REPORTES.exists():
    app.mount("/reportes_atd", StaticFiles(directory=str(_ATD_REPORTES)), name="reportes_atd")

if _WWW_MAPAS.exists():
    app.mount("/mapas", StaticFiles(directory=str(_WWW_MAPAS)), name="mapas")

if _FRONTEND_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(_FRONTEND_DIR / "assets")), name="assets")

_OBS = _FRONTEND_DIR / "observatorio"
if _OBS.exists():
    app.mount(
        "/observatorio-criterios-tecnicos",
        StaticFiles(directory=str(_OBS), html=True),
        name="observatorio",
    )
