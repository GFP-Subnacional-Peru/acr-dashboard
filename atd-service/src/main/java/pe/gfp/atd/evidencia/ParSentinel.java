package pe.gfp.atd.evidencia;

import java.net.URI;
import java.net.URLDecoder;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/**
 * Guarda el par antes/después del reporte. Las dos imágenes usan el mismo recuadro,
 * centrado en el polígono, para que la fotointerpretación compare el mismo terreno.
 * Se prefiere nubosidad de hasta 30 %; si no hay, entra la escena más despejada hasta 80 %.
 */
@Service
public class ParSentinel {

    private static final Logger log = LoggerFactory.getLogger(ParSentinel.class);
    private static final double MAX_NUBES = 30;
    private static final double TOPE_NUBES = 80;
    private static final int ANTES_DESDE = 120;
    private static final int ANTES_HASTA = 8;
    private static final int DESPUES_HASTA = 60;

    private final JdbcTemplate jdbc;
    private final SentinelCatalogo catalogo;
    private final HttpClient http = HttpClient.newBuilder()
            .followRedirects(HttpClient.Redirect.NORMAL)
            .connectTimeout(Duration.ofSeconds(15))
            .build();

    public ParSentinel(JdbcTemplate jdbc, SentinelCatalogo catalogo) {
        this.jdbc = jdbc;
        this.catalogo = catalogo;
    }

    public void asegurar(String codigo) {
        List<Punto> puntos = jdbc.query("""
                SELECT id, ST_X(centroide) AS lon, ST_Y(centroide) AS lat, fecha_imagen,
                       ST_XMin(geom) AS oeste, ST_YMin(geom) AS sur, ST_XMax(geom) AS este, ST_YMax(geom) AS norte
                  FROM alerta WHERE codigo = ?
                """, (rs, i) -> new Punto(rs.getLong("id"), rs.getDouble("lon"), rs.getDouble("lat"),
                        rs.getObject("fecha_imagen", LocalDate.class),
                        rs.getObject("oeste") == null ? Double.NaN : rs.getDouble("oeste"),
                        rs.getObject("sur") == null ? Double.NaN : rs.getDouble("sur"),
                        rs.getObject("este") == null ? Double.NaN : rs.getDouble("este"),
                        rs.getObject("norte") == null ? Double.NaN : rs.getDouble("norte")), codigo);
        if (puntos.isEmpty() || puntos.get(0).fecha() == null) {
            return;
        }
        Punto p = puntos.get(0);
        double[] caja = cajaCuadrada(p);
        LocalDate det = p.fecha();
        if (!coincide(p.id(), "antes", caja)) {
            try {
                guardarLado(p, "antes", det.minusDays(ANTES_DESDE), det.minusDays(ANTES_HASTA), det, true, caja);
            } catch (RuntimeException e) {
                log.warn("No se guardó la escena anterior de {}: {}", codigo, e.toString());
            }
        }
        if (!coincide(p.id(), "despues", caja)) {
            try {
                guardarLado(p, "despues", det, det.plusDays(DESPUES_HASTA), det, false, caja);
            } catch (RuntimeException e) {
                log.warn("No se guardó la escena posterior de {}: {}", codigo, e.toString());
            }
        }
    }

    private void guardarLado(Punto p, String momento, LocalDate desde, LocalDate hasta, LocalDate det, boolean anterior, double[] caja) {
        BusquedaSentinel busqueda = catalogo.buscar(p.lon(), p.lat(), desde, hasta, TOPE_NUBES);
        Optional<EscenaLibre> elegida = elegir(busqueda.escenas(), det, anterior);
        if (elegida.isEmpty()) {
            log.info("Sin escena Sentinel de hasta {} % para {} ({})", MAX_NUBES, p, momento);
            return;
        }
        EscenaLibre escena = elegida.get();
        byte[] png = descargar(escena, caja);
        if (png == null) {
            log.warn("No se pudo descargar el recorte {} de {}", momento, escena.escenaId());
            return;
        }
        String mime = png[0] == (byte) 0xFF ? "image/jpeg" : "image/png";
        double xmin = caja[0];
        double ymin = caja[1];
        double xmax = caja[2];
        double ymax = caja[3];
        Long escenaId = jdbc.queryForObject("""
                INSERT INTO escena (alerta_id, momento, proveedor, escena_id, fecha, nubosidad, nubosidad_escena,
                                    publica, rec_xmin, rec_ymin, rec_xmax, rec_ymax)
                VALUES (?, ?, 'sentinel2', ?, ?, ?, ?, TRUE, ?, ?, ?, ?)
                ON CONFLICT (alerta_id, momento, proveedor) DO UPDATE SET
                    escena_id = EXCLUDED.escena_id,
                    fecha = EXCLUDED.fecha,
                    nubosidad = EXCLUDED.nubosidad,
                    nubosidad_escena = EXCLUDED.nubosidad_escena,
                    publica = TRUE,
                    rec_xmin = EXCLUDED.rec_xmin,
                    rec_ymin = EXCLUDED.rec_ymin,
                    rec_xmax = EXCLUDED.rec_xmax,
                    rec_ymax = EXCLUDED.rec_ymax
                RETURNING id
                """, Long.class, p.id(), momento, escena.escenaId(), LocalDate.parse(escena.fecha()),
                escena.nubes(), escena.nubes(), xmin, ymin, xmax, ymax);
        jdbc.update("""
                INSERT INTO evidencia (alerta_id, escena_id, tipo, contenido, mime, ruta)
                VALUES (?, ?, ?, ?, ?, 'sentinel2')
                ON CONFLICT (alerta_id, tipo) WHERE tipo IN ('chip_antes', 'chip_despues') DO UPDATE SET
                    escena_id = EXCLUDED.escena_id,
                    contenido = EXCLUDED.contenido,
                    mime = EXCLUDED.mime
                """, p.id(), escenaId, "chip_" + momento, png, mime);
    }

    /** El chip ya guardado cubre el mismo recuadro que el polígono de ahora. */
    private boolean coincide(long alertaId, String momento, double[] caja) {
        List<double[]> filas = jdbc.query("""
                SELECT e.rec_xmin, e.rec_ymin, e.rec_xmax, e.rec_ymax
                  FROM evidencia v
                  JOIN escena e ON e.id = v.escena_id
                 WHERE v.alerta_id = ? AND v.tipo = ? AND v.contenido IS NOT NULL AND e.publica
                   AND e.rec_xmin IS NOT NULL
                """, (rs, i) -> new double[] {
                        rs.getDouble(1), rs.getDouble(2), rs.getDouble(3), rs.getDouble(4)},
                alertaId, "chip_" + momento);
        if (filas.isEmpty()) {
            return false;
        }
        double[] r = filas.get(0);
        for (int i = 0; i < 4; i++) {
            if (Math.abs(r[i] - caja[i]) > 2) {
                return false;
            }
        }
        return true;
    }

    private static Optional<EscenaLibre> elegir(List<EscenaLibre> escenas, LocalDate det, boolean anterior) {
        return escenas.stream()
                .filter(e -> e.fecha() != null && e.fecha().length() >= 10)
                .filter(e -> {
                    LocalDate f = LocalDate.parse(e.fecha());
                    long delta = ChronoUnit.DAYS.between(f, det);
                    return anterior ? delta >= ANTES_HASTA : delta <= 0;
                })
                .min(Comparator.comparingInt((EscenaLibre e) -> e.nubes() <= MAX_NUBES ? 0 : 1)
                        .thenComparingDouble(EscenaLibre::nubes)
                        .thenComparingLong(e -> Math.abs(ChronoUnit.DAYS.between(LocalDate.parse(e.fecha()), det))));
    }

    private byte[] descargar(EscenaLibre escena, double[] caja) {
        byte[] titiler = leer(urlTitiler(escena, caja));
        if (titiler != null) {
            return titiler;
        }
        byte[] esri = leer(urlEsri(escena, caja));
        if (esri == null) {
            log.warn("Sin recorte para {}", escena.escenaId());
        }
        return esri;
    }

    /** El mismo recuadro del polígono sobre el COG de esa fecha. */
    private static String urlTitiler(EscenaLibre escena, double[] caja) {
        String rec = escena.recorte();
        int i = rec == null ? -1 : rec.indexOf("url=");
        if (i < 0) {
            return "";
        }
        String cog = URLDecoder.decode(rec.substring(i + 4), StandardCharsets.UTF_8);
        return "https://titiler.xyz/cog/bbox/"
                + lon(caja[0]) + "," + lat(caja[1]) + "," + lon(caja[2]) + "," + lat(caja[3])
                + ".png?coord-crs=epsg:4326&width=640&height=640&url="
                + URLEncoder.encode(cog, StandardCharsets.UTF_8);
    }

    /** La misma escena y el mismo recuadro, por el servicio de Sentinel-2 del mapa. */
    private static String urlEsri(EscenaLibre escena, double[] caja) {
        LocalDate dia = LocalDate.parse(escena.fecha());
        String where = "acquisitiondate >= timestamp '" + dia + " 00:00:00' AND acquisitiondate < timestamp '"
                + dia.plusDays(1) + " 00:00:00'";
        String mosaic = URLEncoder.encode(
                "{\"mosaicMethod\":\"esriMosaicAttribute\",\"sortField\":\"acquisitiondate\","
                        + "\"sortValue\":\"2099/12/31\",\"ascending\":true,\"where\":\"" + where + "\"}",
                StandardCharsets.UTF_8);
        String render = URLEncoder.encode("{\"rasterFunction\":\"Natural Color\"}", StandardCharsets.UTF_8);
        return "https://sentinel.arcgis.com/arcgis/rest/services/Sentinel2/ImageServer/exportImage"
                + "?bbox=" + caja[0] + "," + caja[1] + "," + caja[2] + "," + caja[3]
                + "&bboxSR=3857&imageSR=3857&size=640,640&format=png&f=image"
                + "&mosaicRule=" + mosaic + "&renderingRule=" + render;
    }

    /** Recuadro cuadrado en Web Mercator, con margen, para que antes y después coincidan. */
    private static double[] cajaCuadrada(Punto p) {
        double o = p.oeste();
        double s = p.sur();
        double e = p.este();
        double n = p.norte();
        if (!Double.isFinite(o) || !Double.isFinite(s) || e <= o || n <= s) {
            o = p.lon() - 0.004;
            e = p.lon() + 0.004;
            s = p.lat() - 0.004;
            n = p.lat() + 0.004;
        }
        double padLon = Math.max((e - o) * 0.6, 0.002);
        double padLat = Math.max((n - s) * 0.6, 0.002);
        o -= padLon;
        e += padLon;
        s -= padLat;
        n += padLat;
        double x0 = x3857(o);
        double y0 = y3857(s);
        double x1 = x3857(e);
        double y1 = y3857(n);
        double cx = (x0 + x1) / 2;
        double cy = (y0 + y1) / 2;
        double lado = Math.max(x1 - x0, y1 - y0);
        return new double[] {cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2};
    }

    private byte[] leer(String url) {
        if (url == null || url.isBlank()) {
            return null;
        }
        try {
            HttpRequest req = HttpRequest.newBuilder(URI.create(url))
                    .timeout(Duration.ofSeconds(40))
                    .header("User-Agent", "gfp-atd/1.0")
                    .GET()
                    .build();
            HttpResponse<byte[]> res = http.send(req, HttpResponse.BodyHandlers.ofByteArray());
            byte[] cuerpo = res.body();
            if (res.statusCode() != 200 || cuerpo == null || cuerpo.length < 800 || cuerpo.length > 4_000_000) {
                log.warn("Recorte HTTP {} ({} bytes) {}", res.statusCode(), cuerpo == null ? 0 : cuerpo.length, url);
                return null;
            }
            boolean png = cuerpo[0] == (byte) 0x89 && cuerpo[1] == 0x50;
            boolean jpeg = cuerpo[0] == (byte) 0xFF && cuerpo[1] == (byte) 0xD8;
            if (!png && !jpeg) {
                log.warn("El recorte no es una imagen: {}", url);
                return null;
            }
            return cuerpo;
        } catch (Exception e) {
            log.warn("Recorte Sentinel no disponible: {}", e.toString());
            return null;
        }
    }

    private static double lon(double x) {
        return x * 180.0 / 20037508.342789244;
    }

    private static double lat(double y) {
        double merc = y * 180.0 / 20037508.342789244;
        return Math.toDegrees(2 * Math.atan(Math.exp(Math.toRadians(merc))) - Math.PI / 2);
    }

    private static double x3857(double lon) {
        return lon * 20037508.342789244 / 180.0;
    }

    private static double y3857(double lat) {
        double y = Math.log(Math.tan(Math.toRadians(90 + lat) / 2.0)) / (Math.PI / 180.0);
        return y * 20037508.342789244 / 180.0;
    }

    private record Punto(long id, double lon, double lat, LocalDate fecha,
                         double oeste, double sur, double este, double norte) {
    }
}
