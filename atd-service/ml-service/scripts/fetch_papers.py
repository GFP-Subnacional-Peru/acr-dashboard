"""Descarga los artículos que sostienen el motor IA y extrae su texto.

Los de arXiv se piden por identificador a la API oficial (export.arxiv.org),
con una pausa de 3 s entre pedidos, como pide arXiv. Los de acceso abierto
fuera de arXiv se intentan por su enlace PDF; si el editor bloquea la
descarga automática, el índice lo anota como no descargado y deja la URL.

Los PDF y el texto quedan fuera de git (derechos de cada editor). Lo que sí
se versiona es papers/fuentes.json: título, autores, fecha, URL y sha256.

Uso, desde ml-service/:
    python scripts/fetch_papers.py
    python scripts/fetch_papers.py --buscar "spectral super-resolution SSRON"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PAPERS = RAIZ / "papers"
TEXTO = PAPERS / "texto"
INDICE = PAPERS / "fuentes.json"

API_ARXIV = "https://export.arxiv.org/api/query"
ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
AGENTE = "gfp-atd-ml-service/1.0 (monitoreo ACR Loreto; contacto: GFP Subnacional)"
PAUSA_ARXIV = 3.1

ARXIV = {
    "2605.15397": "ELDOR: minería aurífera ilegal en la Amazonía (dataset y benchmark)",
    "2610.21238": "CASID: dataset satelital consciente del clima para adaptación de dominio",
    "2509.15868": "LC-SLab: clasificación de cobertura por objetos con etiquetas dispersas",
    "2406.14220": "Evaluación de segmentación semántica para cobertura (multi e hiperespectral)",
    "2609.35410": "SSRON: superresolución espectral con operadores residuales",
    "2608.24715": "Superresolución de máscaras de nubes",
    "2505.24799": "Sen4x: superresolución de una y varias imágenes Sentinel-2",
}

ABIERTOS = [
    {
        "id": "mccallum2023",
        "titulo": "Crowd-Driven Deep Learning Tracks Amazon Deforestation",
        "referencia": "McCallum et al. (2023). Remote Sensing 15(21), 5204. doi:10.3390/rs15215204",
        "pdf": "https://www.mdpi.com/2072-4292/15/21/5204/pdf",
        "pagina": "https://www.mdpi.com/2072-4292/15/21/5204",
        "uso": "Base de la ResNet18 que ya propone la causa en el visor.",
    },
    {
        "id": "reiche2021",
        "titulo": "Forest disturbance alerts for the Congo Basin using Sentinel-1",
        "referencia": "Reiche et al. (2021). Environ. Res. Lett. 16, 024005. doi:10.1088/1748-9326/abd0a8",
        "pdf": "https://iopscience.iop.org/article/10.1088/1748-9326/abd0a8/pdf",
        "pagina": "https://iopscience.iop.org/article/10.1088/1748-9326/abd0a8",
        "uso": "Alertas RADD: radar Sentinel-1, actualización bayesiana, unidad mínima 0,2 ha.",
    },
    {
        "id": "reiche2024",
        "titulo": "Integrating satellite-based forest disturbance alerts improves detection timeliness and confidence",
        "referencia": "Reiche et al. (2024). Environ. Res. Lett. 19, 054011. doi:10.1088/1748-9326/ad2d82",
        "pdf": "https://iopscience.iop.org/article/10.1088/1748-9326/ad2d82/pdf",
        "pagina": "https://iopscience.iop.org/article/10.1088/1748-9326/ad2d82",
        "uso": "Reglas de confianza al combinar RADD, GLAD-S2 y GLAD-L.",
    },
    {
        "id": "vargas2019",
        "titulo": "Early warning tropical forest loss alerts in Peru using Landsat",
        "referencia": "Vargas et al. (2019). Environ. Res. Commun. 1, 121002. doi:10.1088/2515-7620/ab4ec3",
        "pdf": "https://iopscience.iop.org/article/10.1088/2515-7620/ab4ec3/pdf",
        "pagina": "https://iopscience.iop.org/article/10.1088/2515-7620/ab4ec3",
        "uso": "Método de las alertas de GeoBosques (PNCB): Landsat y mezcla espectral.",
    },
]


def pedir(url: str, timeout: int = 90) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read()


def slug(texto: str, largo: int = 60) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", texto).strip("_").lower()
    return s[:largo].rstrip("_")


def entradas_arxiv(consulta: dict) -> list[dict]:
    url = API_ARXIV + "?" + urllib.parse.urlencode(consulta)
    raiz = ET.fromstring(pedir(url))
    out = []
    for e in raiz.findall("a:entry", ATOM):
        enlace = e.findtext("a:id", default="", namespaces=ATOM).strip()
        ident = enlace.rsplit("/abs/", 1)[-1]
        base = re.sub(r"v\d+$", "", ident)
        pdf = next((l.get("href") for l in e.findall("a:link", ATOM) if l.get("title") == "pdf"), None)
        out.append({
            "id": base,
            "version": ident,
            "titulo": " ".join(e.findtext("a:title", default="", namespaces=ATOM).split()),
            "autores": [a.findtext("a:name", default="", namespaces=ATOM) for a in e.findall("a:author", ATOM)],
            "publicado": e.findtext("a:published", default="", namespaces=ATOM)[:10],
            "resumen": " ".join(e.findtext("a:summary", default="", namespaces=ATOM).split()),
            "categoria": (e.find("arxiv:primary_category", ATOM).get("term")
                          if e.find("arxiv:primary_category", ATOM) is not None else None),
            "pagina": f"https://arxiv.org/abs/{ident}",
            "pdf": pdf or f"https://arxiv.org/pdf/{ident}",
        })
    return out


def es_pdf(datos: bytes) -> bool:
    return datos[:5] == b"%PDF-"


def extraer_texto(pdf: Path, destino: Path) -> int:
    try:
        import pymupdf
    except ImportError:
        print("  (sin pymupdf: no extraigo texto)")
        return 0
    with pymupdf.open(pdf) as doc:
        paginas = doc.page_count
        partes = [f"\n\n===== página {i + 1} =====\n{p.get_text('text')}" for i, p in enumerate(doc)]
    destino.write_text("".join(partes), encoding="utf-8")
    return paginas


def bajar(registro: dict, nombre: str) -> dict:
    pdf = PAPERS / f"{nombre}.pdf"
    registro = dict(registro)
    try:
        if not pdf.exists() or not es_pdf(pdf.read_bytes()[:5]):
            datos = pedir(registro["pdf"], timeout=180)
            if not es_pdf(datos):
                raise ValueError("el servidor no devolvió un PDF (posible bloqueo de descarga automática)")
            pdf.write_bytes(datos)
        datos = pdf.read_bytes()
        registro["archivo"] = pdf.name
        registro["sha256"] = hashlib.sha256(datos).hexdigest()
        registro["bytes"] = len(datos)
        registro["paginas"] = extraer_texto(pdf, TEXTO / f"{nombre}.txt")
        registro["descargado"] = True
        print(f"  ok  {pdf.name}  ({registro['paginas']} págs.)")
    except (urllib.error.URLError, ValueError, TimeoutError, OSError) as exc:
        registro["descargado"] = False
        registro["motivo"] = str(exc)[:200]
        print(f"  NO  {nombre}: {registro['motivo']}")
    return registro


def principal(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--buscar", help="Busca en arXiv por texto y lista resultados, sin descargar")
    ap.add_argument("--sin-abiertos", action="store_true", help="Solo arXiv")
    args = ap.parse_args(argv)

    if args.buscar:
        for r in entradas_arxiv({"search_query": f"all:{args.buscar}", "max_results": 10, "sortBy": "relevance"}):
            print(f"{r['id']}  {r['publicado']}  {r['titulo']}")
        return 0

    PAPERS.mkdir(parents=True, exist_ok=True)
    TEXTO.mkdir(parents=True, exist_ok=True)
    indice = {"generado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "arxiv": [], "abiertos": []}

    print("arXiv:")
    metas = {m["id"]: m for m in entradas_arxiv({"id_list": ",".join(ARXIV), "max_results": len(ARXIV)})}
    for ident, uso in ARXIV.items():
        meta = metas.get(ident)
        if meta is None:
            print(f"  NO  {ident}: arXiv no devuelve ese identificador")
            indice["arxiv"].append({"id": ident, "uso": uso, "descargado": False, "motivo": "identificador inexistente"})
            continue
        time.sleep(PAUSA_ARXIV)
        indice["arxiv"].append(bajar(meta | {"uso": uso}, f"{ident}_{slug(meta['titulo'])}"))

    if not args.sin_abiertos:
        print("Acceso abierto fuera de arXiv:")
        for fuente in ABIERTOS:
            indice["abiertos"].append(bajar(fuente, fuente["id"]))
            time.sleep(1.0)

    INDICE.write_text(json.dumps(indice, ensure_ascii=False, indent=2), encoding="utf-8")
    total = sum(1 for g in ("arxiv", "abiertos") for r in indice[g] if r.get("descargado"))
    print(f"Índice: {INDICE}  ({total} PDF descargados)")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
