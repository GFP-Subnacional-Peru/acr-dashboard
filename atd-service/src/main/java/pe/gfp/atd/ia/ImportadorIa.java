package pe.gfp.atd.ia;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/**
 * Pide al motor la búsqueda de candidatas propias en un ACR y, cuando termina, las guarda en
 * candidata_ia. Cada corrida queda en ingesta (fuente ia_propia) con el id del trabajo.
 */
@Service
public class ImportadorIa {

    private static final Logger log = LoggerFactory.getLogger(ImportadorIa.class);
    private static final Duration PAUSA = Duration.ofSeconds(30);
    private static final Duration TOPE = Duration.ofHours(12);

    private final JdbcTemplate jdbc;
    private final MotorIa motor;
    private final ObjectMapper json;

    public ImportadorIa(JdbcTemplate jdbc, MotorIa motor, ObjectMapper json) {
        this.jdbc = jdbc;
        this.motor = motor;
        this.json = json;
    }

    public Map<String, Object> lanzar(String acr, LocalDate desde, LocalDate hasta, boolean sentinel1) {
        List<String> geoms = jdbc.queryForList("""
                SELECT ST_AsGeoJSON(geom, 6) FROM territorio WHERE codigo = ? AND tipo = 'ACR' AND geom IS NOT NULL
                """, String.class, acr);
        if (geoms.isEmpty()) {
            throw new IllegalArgumentException("ACR sin límite cargado: " + acr);
        }
        ObjectNode cuerpo = json.createObjectNode();
        cuerpo.put("acr_codigo", acr);
        try {
            cuerpo.set("geometria", json.readTree(geoms.get(0)));
        } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
            throw new IllegalStateException("Límite del ACR ilegible", e);
        }
        cuerpo.put("t2_desde", desde.toString());
        cuerpo.put("t2_hasta", hasta.toString());
        cuerpo.put("usar_sentinel1", sentinel1);
        cuerpo.put("max_fechas", 4);
        JsonNode t = motor.lanzarDeteccion(cuerpo);
        String trabajo = t.path("id").asText();
        Long ingesta = jdbc.queryForObject("""
                INSERT INTO ingesta (fuente, detalle) VALUES ('ia_propia', ?) RETURNING id
                """, Long.class, "trabajo " + trabajo + " · " + acr + " · T2 " + desde + "/" + hasta);
        Thread.startVirtualThread(() -> esperar(trabajo, ingesta, acr));
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("trabajo", trabajo);
        out.put("ingesta", ingesta);
        out.put("acr", acr);
        out.put("mensaje", t.path("mensaje").asText(""));
        return out;
    }

    /** Reanuda un trabajo que el motor ya terminó, p. ej. si el visor se reinició mientras corría. */
    public int recoger(String trabajo, String acr) {
        JsonNode t = motor.trabajo(trabajo);
        if (!"listo".equals(t.path("estado").asText())) {
            throw new IllegalStateException("El trabajo " + trabajo + " está " + t.path("estado").asText());
        }
        return guardar(t.path("resultado"), trabajo, acr);
    }

    private void esperar(String trabajo, long ingesta, String acr) {
        Instant limite = Instant.now().plus(TOPE);
        try {
            while (Instant.now().isBefore(limite)) {
                Thread.sleep(PAUSA);
                JsonNode t = motor.trabajo(trabajo);
                String estado = t.path("estado").asText();
                if ("listo".equals(estado)) {
                    int n = guardar(t.path("resultado"), trabajo, acr);
                    cerrar(ingesta, "ok", n, t.path("mensaje").asText(""));
                    log.info("Motor IA {}: {} candidatas nuevas en {}", trabajo, n, acr);
                    return;
                }
                if ("error".equals(estado)) {
                    cerrar(ingesta, "error", 0, t.path("mensaje").asText("error"));
                    return;
                }
            }
            cerrar(ingesta, "error", 0, "sin respuesta en " + TOPE.toHours() + " h");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (RuntimeException e) {
            log.warn("Motor IA {} sin cerrar: {}", trabajo, e.toString());
            cerrar(ingesta, "error", 0, e.getMessage());
        }
    }

    private void cerrar(long ingesta, String estado, int nuevas, String detalle) {
        jdbc.update("""
                UPDATE ingesta SET estado = ?, terminado_en = now(), n_nuevas = ?,
                       detalle = left(coalesce(detalle, '') || ' · ' || ?, 2000)
                 WHERE id = ?
                """, estado, nuevas, detalle == null ? "" : detalle, ingesta);
    }

    /** Inserta las candidatas que no repiten una anterior (más de la mitad de su área ya registrada). */
    int guardar(JsonNode coleccion, String trabajo, String acr) {
        int n = 0;
        int i = 0;
        String prefijo = "IA-" + trabajo.substring(0, Math.min(6, trabajo.length())).toUpperCase(Locale.ROOT);
        for (JsonNode f : coleccion.path("features")) {
            i++;
            JsonNode p = f.path("properties");
            String codigo = prefijo + "-" + String.format("%04d", i);
            n += jdbc.update("""
                    WITH g AS (
                        SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(
                                   ST_SetSRID(ST_GeomFromGeoJSON(?::text), 4326)), 3)) AS geom)
                    INSERT INTO candidata_ia (codigo, acr_codigo, tipo, superficie_ha, probabilidad, t1, t2,
                                              alerta_codigo, propiedades, geom, centroide, trabajo)
                    SELECT ?::text, ?::text, ?::text, ?::numeric, ?::numeric, ?::text, ?::text,
                           (SELECT a.codigo FROM alerta a
                             WHERE ST_Intersects(a.geom, g.geom)
                             ORDER BY ST_Area(ST_Intersection(a.geom, g.geom)) DESC LIMIT 1),
                           ?::jsonb, g.geom, ST_PointOnSurface(g.geom), ?::text
                      FROM g
                     WHERE NOT ST_IsEmpty(g.geom)
                       AND NOT EXISTS (
                           SELECT 1 FROM candidata_ia c
                            WHERE ST_Intersects(c.geom, g.geom)
                              AND ST_Area(ST_Intersection(c.geom, g.geom)) >= 0.5 * ST_Area(g.geom))
                    ON CONFLICT (codigo) DO NOTHING
                    """, f.path("geometry").toString(), codigo, acr, p.path("tipo_amenaza").asText("Sin tipo"),
                    p.path("area_ha").asDouble(0), p.path("prob_media").isNumber() ? p.path("prob_media").asDouble() : null,
                    p.path("t1").asText(null), p.path("t2").asText(null), p.toString(), trabajo);
        }
        return n;
    }
}
