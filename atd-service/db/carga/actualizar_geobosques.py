# -*- coding: utf-8 -*-
"""Baja el ráster oficial de GeoBosques, carga los días nuevos y deja el SQL.

El zip público es Alertas Tempranas 2026 – PNCB (Ráster), id 361 de la
página de descargas. El nombre del tif trae el último día (01_304 = 31 de
octubre de 2026, contado desde el 31 de diciembre de 2025). Solo entran los
días posteriores al último ya migrado. No marca validada.
"""
import json
import re
import zipfile
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

import rasterio
from rasterio.features import geometry_mask, shapes
from rasterio.warp import transform_geom
from rasterio.windows import from_bounds, transform as win_transform
from shapely.geometry import MultiPolygon, mapping, shape

URL = (
    "https://geobosques.minam.gob.pe/geobosque/descargas_geobosque/"
    "alerta/espaciales/Alertas_PNCB_raster_2026.zip"
)
AQUI = Path(__file__).resolve().parent
GDB = AQUI.parents[1] / "db" / "gdb" / "_descarga_2026"
MIGRACIONES = AQUI.parents[1] / "src" / "main" / "resources" / "db" / "migration"
LIMITES = AQUI.parents[1] / "src" / "main" / "resources" / "static" / "limites"
GEOJSON = AQUI / "geobosques_nuevas.geojson"
ORIGEN = date(2025, 12, 31)
MIN_HA = 0.09


def bajar():
    GDB.mkdir(parents=True, exist_ok=True)
    zip_path = GDB / "Alertas_PNCB_raster_2026.zip"
    if not zip_path.exists() or zip_path.stat().st_size < 1000:
        print("descargando", URL, flush=True)
        req = Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=180) as resp:
            zip_path.write_bytes(resp.read())
    destino = GDB / "extraido"
    destino.mkdir(exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(destino)
    tifs = sorted(destino.rglob("PNCB_ATD_UTM_01_*_R.tif"))
    if not tifs:
        raise SystemExit("El zip oficial no trajo el ráster.")
    tif = tifs[-1]
    dia = int(re.search(r"01_(\d+)_R", tif.name).group(1))
    return tif, dia


def ultimo_dia_cargado():
    dias = []
    for sql in MIGRACIONES.glob("V*.sql"):
        dias += [int(n) for n in re.findall(r"PNCB_ATD_UTM_01_(\d+)", sql.read_text(encoding="utf-8", errors="replace"))]
    return max(dias) if dias else 0


def siguientes_codigos():
    sig = {"LOR-2026": 0, "SMA-2026": 0, "CUS-2026": 0}
    for sql in MIGRACIONES.glob("V*.sql"):
        texto = sql.read_text(encoding="utf-8", errors="replace")
        for pref, n in re.findall(r"(LOR|SMA|CUS)-2026-(\d+)", texto):
            sig[f"{pref}-2026"] = max(sig[f"{pref}-2026"], int(n))
    return {k: v + 1 for k, v in sig.items()}


def siguiente_version():
    nums = [int(m.group(1)) for p in MIGRACIONES.glob("V*.sql") if (m := re.match(r"V(\d+)", p.name))]
    return max(nums) + 1 if nums else 1


def territorios():
    for nombre, tipo in (("acr.geojson", "ACR"), ("zi.geojson", "ZI")):
        gj = json.loads((LIMITES / nombre).read_text(encoding="utf-8"))
        for ft in gj["features"]:
            codigo = ft["properties"].get("codigo")
            if not codigo:
                continue
            acr = codigo if tipo == "ACR" else codigo.replace("ZI_", "ACR_")
            yield codigo, acr, tipo, shape(ft["geometry"])


def region_de(acr):
    if acr in {"ACR_AA", "ACR_ANPCH", "ACR_CTT", "ACR_MK", "ACR_MPA"}:
        return "Loreto", "LOR", 1
    if acr in {"ACR_CE", "ACR_BSM"}:
        return "San Martín", "SMA", 2
    if acr in {"ACR_CHQ", "ACR_CHU", "ACR_QK"}:
        return "Cusco", "CUS", 3
    return "", "", 0


def poligonizar(tif, desde, hasta):
    feats = []
    acrs = []
    with rasterio.open(tif) as src:
        print(src.crs, src.width, src.height, "días", desde, hasta, flush=True)
        for codigo, acr, tipo, geom in territorios():
            if tipo == "ACR":
                acrs.append(geom)
            nombre, prefijo, region_id = region_de(acr)
            if not prefijo:
                continue
            gj = transform_geom("EPSG:4326", src.crs, mapping(geom), precision=2)
            minx, miny, maxx, maxy = shape(gj).bounds
            ventana = from_bounds(minx, miny, maxx, maxy, src.transform).intersection(
                rasterio.windows.Window(0, 0, src.width, src.height)
            )
            ventana = ventana.round_offsets().round_lengths()
            if ventana.width < 1 or ventana.height < 1:
                continue
            datos = src.read(1, window=ventana)
            transf = win_transform(ventana, src.transform)
            fuera = geometry_mask([gj], out_shape=datos.shape, transform=transf, invert=False)
            datos = datos.copy()
            datos[fuera] = 0
            datos[(datos < desde) | (datos > hasta)] = 0
            n = 0
            for figura, valor in shapes(datos, mask=datos > 0, transform=transf):
                poly = shape(figura)
                hectareas = poly.area / 10000.0
                if hectareas < MIN_HA:
                    continue
                wgs = shape(transform_geom(src.crs, "EPSG:4326", mapping(poly), precision=6))
                if tipo == "ZI" and any(g.covers(wgs.centroid) for g in acrs):
                    continue
                dia = ORIGEN + timedelta(days=int(valor))
                centro = wgs.centroid
                feats.append({
                    "type": "Feature",
                    "properties": {
                        "region": nombre,
                        "prefijo": prefijo,
                        "region_id": region_id,
                        "acr": acr,
                        "ambito": tipo,
                        "territorio": codigo,
                        "fecha": dia.isoformat(),
                        "dia": int(valor),
                        "ha": round(hectareas, 4),
                        "lon": round(centro.x, 6),
                        "lat": round(centro.y, 6),
                    },
                    "geometry": mapping(wgs),
                })
                n += 1
            print(f"{codigo} {n}", flush=True)
    return feats


def escribir_sql(feats, capa, desde, hasta):
    vistos = set()
    unicos = []
    for ft in feats:
        p = ft["properties"]
        clave = (p["fecha"], round(p["ha"], 2), round(p["lon"], 4), round(p["lat"], 4))
        if clave in vistos:
            continue
        vistos.add(clave)
        unicos.append(ft)
    unicos.sort(key=lambda ft: (ft["properties"]["prefijo"], ft["properties"]["fecha"], ft["properties"]["territorio"]))
    sig = siguientes_codigos()
    lineas = []
    for i, ft in enumerate(unicos, start=1):
        p = ft["properties"]
        serie = f"{p['prefijo']}-2026"
        numero = sig[serie]
        sig[serie] = numero + 1
        codigo = f"{serie}-{numero:04d}"
        p["codigo"] = codigo
        geom = shape(ft["geometry"])
        g = geom if geom.geom_type == "MultiPolygon" else MultiPolygon([geom])
        texto = ("SRID=4326;" + g.wkt).replace("'", "''")
        anio, mes, _dia = p["fecha"].split("-")
        lineas.append(
            "INSERT INTO alerta (codigo, region_id, territorio_codigo, acr_codigo, ambito, anio, mes, "
            "mes_reporte, fecha_imagen, superficie_ha, fuente_id, estado, geom, geom_original, centroide, "
            "origen_gdb, origen_capa, origen_oid) SELECT "
            f"'{codigo}', {p['region_id']}, '{p['territorio']}', '{p['acr']}', '{p['ambito']}', "
            f"{int(anio)}, {int(mes)}, {int(mes)}, DATE '{p['fecha']}', {p['ha']:.4f}, 3, 'pendiente', "
            f"ST_GeomFromEWKT('{texto}'), ST_GeomFromEWKT('{texto}'), "
            f"ST_GeomFromEWKT('SRID=4326;POINT({p['lon']} {p['lat']})'), "
            f"'geobosques_2026', '{capa}', {i} "
            f"WHERE NOT EXISTS (SELECT 1 FROM alerta a WHERE a.codigo = '{codigo}' "
            f"OR (a.origen_gdb, a.origen_capa, a.origen_oid) = ('geobosques_2026', '{capa}', {i}));"
        )
    version = siguiente_version()
    f_desde = (ORIGEN + timedelta(days=desde)).isoformat()
    f_hasta = (ORIGEN + timedelta(days=hasta)).isoformat()
    destino = MIGRACIONES / f"V{version}__alertas_geobosques_{hasta}.sql"
    cabecera = (
        f"-- Días {desde} a {hasta} ({f_desde} a {f_hasta}) del ráster oficial {capa}.\n"
        "-- Entran pendientes. La propuesta de la red queda en propuestas.json.\n"
        "SET search_path = atd, public;\n\n"
    )
    pie = (
        "\nINSERT INTO ingesta (fuente, terminado_en, n_nuevas, n_actualizadas, estado, detalle)\n"
        f"SELECT 'geobosques_2026', now(), {len(unicos)}, 0, 'ok',\n"
        f"       '{f_desde} a {f_hasta}, raster {capa}';\n"
    )
    destino.write_text(cabecera + "\n".join(lineas) + pie, encoding="utf-8", newline="\n")
    GEOJSON.write_text(json.dumps({"type": "FeatureCollection", "features": unicos}, ensure_ascii=False), encoding="utf-8")
    print(f"{len(unicos)} alertas -> {destino.name}", flush=True)
    return destino


def main():
    tif, dia = bajar()
    ultimo = ultimo_dia_cargado()
    print(f"raster {tif.name} día {dia}; último cargado {ultimo}", flush=True)
    if dia <= ultimo:
        print("No hay días nuevos en el zip oficial.")
        return
    feats = poligonizar(tif, ultimo + 1, dia)
    if not feats:
        print("El ráster no tiene polígonos nuevos dentro de las ACR.")
        return
    capa = tif.name.replace("_R.tif", "")
    escribir_sql(feats, capa, ultimo + 1, dia)
    import puntuar_octubre
    puntuar_octubre.GEOJSON = GEOJSON
    puntuar_octubre.main()


if __name__ == "__main__":
    main()
