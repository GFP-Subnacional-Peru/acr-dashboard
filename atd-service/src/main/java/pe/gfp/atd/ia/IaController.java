package pe.gfp.atd.ia;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeParseException;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * Puente con el motor IA. La sugerencia acompaña al especialista al abrir la alerta y las
 * candidatas propias llegan a la bandeja aparte: ninguna de las dos cambia una alerta oficial.
 */
@RestController
@RequestMapping("/api/atd")
public class IaController {

    private static final Pattern PATRON_CODIGO = Pattern.compile("[A-Z]{3}-\\d{4}-\\d{4,6}");
    private static final Pattern PATRON_ACR = Pattern.compile("ACR_[A-Z]{1,12}");
    private static final Pattern PATRON_TRABAJO = Pattern.compile("[a-f0-9]{8,40}");

    private final JdbcTemplate jdbc;
    private final MotorIa motor;
    private final ImportadorIa importador;
    private final ObjectMapper json;

    public IaController(JdbcTemplate jdbc, MotorIa motor, ImportadorIa importador, ObjectMapper json) {
        this.jdbc = jdbc;
        this.motor = motor;
        this.importador = importador;
        this.json = json;
    }

    @GetMapping("/ia/estado")
    public Map<String, Object> estado() {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("activo", motor.activo());
        if (motor.activo()) {
            try {
                out.put("salud", motor.salud());
            } catch (MotorIa.MotorIaError e) {
                out.put("activo", false);
                out.put("error", e.getMessage());
            }
        }
        return out;
    }

    @GetMapping("/alertas/{codigo}/ia")
    public ResponseEntity<?> sugerencia(@PathVariable String codigo,
                                        @RequestParam(defaultValue = "false") boolean recalcular) {
        if (!PATRON_CODIGO.matcher(codigo).matches()) {
            return error(HttpStatus.NOT_FOUND, "Alerta no encontrada");
        }
        if (!motor.activo()) {
            return error(HttpStatus.SERVICE_UNAVAILABLE, "Motor IA apagado");
        }
        List<Map<String, Object>> filas = jdbc.queryForList("""
                SELECT a.id, ST_AsGeoJSON(a.geom, 6) AS geom, a.fecha_imagen,
                       (SELECT e.escena_id FROM escena e WHERE e.alerta_id = a.id
                           AND e.momento = 'antes' AND e.proveedor = 'sentinel2') AS antes,
                       (SELECT e.escena_id FROM escena e WHERE e.alerta_id = a.id
                           AND e.momento = 'despues' AND e.proveedor = 'sentinel2') AS despues
                  FROM alerta a WHERE a.codigo = ?
                """, codigo);
        if (filas.isEmpty()) {
            return error(HttpStatus.NOT_FOUND, "Alerta no encontrada");
        }
        Map<String, Object> a = filas.get(0);
        long id = ((Number) a.get("id")).longValue();
        String antes = (String) a.get("antes");
        String despues = (String) a.get("despues");
        if (!recalcular) {
            List<String> previa = jdbc.queryForList("""
                    SELECT respuesta::text FROM sugerencia_ia
                     WHERE alerta_id = ? AND escena_antes IS NOT DISTINCT FROM ? AND escena_despues IS NOT DISTINCT FROM ?
                    """, String.class, id, antes, despues);
            if (!previa.isEmpty()) {
                return ResponseEntity.ok(leer(previa.get(0)));
            }
        }
        ObjectNode cuerpo = json.createObjectNode();
        cuerpo.put("codigo", codigo);
        cuerpo.set("geometria", leer((String) a.get("geom")));
        if (antes != null && despues != null) {
            cuerpo.put("escena_antes", antes);
            cuerpo.put("escena_despues", despues);
        }
        if (a.get("fecha_imagen") != null) {
            cuerpo.put("fecha_deteccion", a.get("fecha_imagen").toString());
        }
        JsonNode r;
        try {
            r = motor.clasificar(cuerpo);
        } catch (MotorIa.MotorIaError e) {
            return error(HttpStatus.valueOf(e.estado() == 404 || e.estado() == 422 ? e.estado() : 502), e.getMessage());
        }
        JsonNode esc = r.path("escenas");
        jdbc.update("""
                INSERT INTO sugerencia_ia (alerta_id, clase, causa, causa_id, confianza, nivel, calibrado,
                                           escena_antes, escena_despues, respuesta)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?::jsonb)
                ON CONFLICT (alerta_id) DO UPDATE SET
                    clase = EXCLUDED.clase, causa = EXCLUDED.causa, causa_id = EXCLUDED.causa_id,
                    confianza = EXCLUDED.confianza, nivel = EXCLUDED.nivel, calibrado = EXCLUDED.calibrado,
                    escena_antes = EXCLUDED.escena_antes, escena_despues = EXCLUDED.escena_despues,
                    respuesta = EXCLUDED.respuesta, creado_en = now()
                """, id, r.path("clase").asText(), r.path("causa_probable").asText(null),
                r.path("causa_id").isNumber() ? r.path("causa_id").asInt() : null,
                r.path("confianza").asDouble(0), r.path("nivel").asText("Bajo"), r.path("calibrado").asBoolean(false),
                antes != null ? antes : esc.path("antes").asText(null),
                despues != null ? despues : esc.path("despues").asText(null), r.toString());
        return ResponseEntity.ok(r);
    }

    @GetMapping("/ia/candidatas")
    public ResponseEntity<?> candidatas(@RequestParam String acr, @RequestParam(required = false) String estado) {
        if (!PATRON_ACR.matcher(acr).matches()) {
            return error(HttpStatus.BAD_REQUEST, "ACR no válido");
        }
        if (estado != null && !List.of("candidata", "confirmada", "descartada").contains(estado)) {
            return error(HttpStatus.BAD_REQUEST, "Estado no válido");
        }
        String fc = jdbc.queryForObject("""
                SELECT json_build_object('type', 'FeatureCollection', 'features', COALESCE(json_agg(json_build_object(
                         'type', 'Feature',
                         'id', c.id,
                         'geometry', ST_AsGeoJSON(c.geom, 6)::json,
                         'properties', json_build_object(
                             'id', c.id, 'codigo', c.codigo, 'origen', c.origen, 'tipo', c.tipo,
                             'superficie_ha', round(c.superficie_ha, 2), 'probabilidad', c.probabilidad,
                             't1', c.t1, 't2', c.t2, 'alerta_codigo', c.alerta_codigo, 'estado', c.estado,
                             'nota', c.nota, 'revisado_por', c.revisado_por,
                             'mensaje', c.propiedades ->> 'mensaje',
                             'lon', round(ST_X(c.centroide)::numeric, 6), 'lat', round(ST_Y(c.centroide)::numeric, 6)))
                         ORDER BY c.estado = 'candidata' DESC, c.superficie_ha DESC), '[]'::json))::text
                  FROM candidata_ia c
                 WHERE c.acr_codigo = ? AND (?::text IS NULL OR c.estado = ?::text)
                """, String.class, acr, estado, estado);
        return ResponseEntity.ok().header("Content-Type", "application/geo+json").body(fc);
    }

    @PostMapping("/ia/candidatas/importar")
    public ResponseEntity<?> importar(@RequestBody Map<String, Object> cuerpo) {
        if (!motor.activo()) {
            return error(HttpStatus.SERVICE_UNAVAILABLE, "Motor IA apagado");
        }
        String acr = texto(cuerpo.get("acr"));
        if (!PATRON_ACR.matcher(acr).matches()) {
            return error(HttpStatus.BAD_REQUEST, "ACR no válido");
        }
        String trabajo = texto(cuerpo.get("trabajo"));
        try {
            if (!trabajo.isEmpty()) {
                if (!PATRON_TRABAJO.matcher(trabajo).matches()) {
                    return error(HttpStatus.BAD_REQUEST, "Trabajo no válido");
                }
                return ResponseEntity.ok(Map.of("trabajo", trabajo, "nuevas", importador.recoger(trabajo, acr)));
            }
            LocalDate hasta = cuerpo.get("hasta") == null ? LocalDate.now(ZoneId.of("America/Lima"))
                    : LocalDate.parse(texto(cuerpo.get("hasta")));
            int dias = cuerpo.get("dias") instanceof Number d ? d.intValue() : 30;
            LocalDate desde = cuerpo.get("desde") == null ? hasta.minusDays(Math.max(7, Math.min(dias, 120)))
                    : LocalDate.parse(texto(cuerpo.get("desde")));
            if (desde.isAfter(hasta)) {
                return error(HttpStatus.BAD_REQUEST, "La fecha inicial es posterior a la final");
            }
            boolean s1 = Boolean.TRUE.equals(cuerpo.get("sentinel1"));
            return ResponseEntity.status(HttpStatus.ACCEPTED).body(importador.lanzar(acr, desde, hasta, s1));
        } catch (DateTimeParseException e) {
            return error(HttpStatus.BAD_REQUEST, "Fecha no válida");
        } catch (IllegalArgumentException | IllegalStateException e) {
            return error(HttpStatus.BAD_REQUEST, e.getMessage());
        } catch (MotorIa.MotorIaError e) {
            return error(HttpStatus.BAD_GATEWAY, e.getMessage());
        }
    }

    @PutMapping("/ia/candidatas/{id}")
    public ResponseEntity<?> revisar(@PathVariable long id, @RequestBody Map<String, Object> cuerpo) {
        String estado = texto(cuerpo.get("estado"));
        if (!List.of("candidata", "confirmada", "descartada").contains(estado)) {
            return error(HttpStatus.BAD_REQUEST, "Estado no válido");
        }
        String nota = texto(cuerpo.get("nota"));
        String quien = texto(cuerpo.get("especialista"));
        int n = jdbc.update("""
                UPDATE candidata_ia SET estado = ?, nota = NULLIF(left(?, 250), ''),
                       revisado_por = NULLIF(left(?, 80), ''), revisado_en = now()
                 WHERE id = ?
                """, estado, nota, quien, id);
        if (n == 0) {
            return error(HttpStatus.NOT_FOUND, "Candidata no encontrada");
        }
        return ResponseEntity.ok(Map.of("id", id, "estado", estado));
    }

    private JsonNode leer(String texto) {
        try {
            return json.readTree(texto);
        } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
            throw new IllegalStateException("JSON ilegible en la base", e);
        }
    }

    private static String texto(Object v) {
        return v == null ? "" : v.toString().trim();
    }

    private static ResponseEntity<Map<String, String>> error(HttpStatus status, String mensaje) {
        return ResponseEntity.status(status).body(Map.of("error", mensaje));
    }
}
