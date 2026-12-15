package pe.gfp.atd.opinion;

import java.util.ArrayDeque;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/**
 * Recibe una opinión pública: «esta alerta me parece de otro tipo».
 * No clasifica la alerta ni marca nada como validado.
 */
@RestController
public class OpinionController {

    private static final Pattern PATRON_CODIGO = Pattern.compile("[A-Z]{3}-\\d{4}-\\d{4,6}");
    private static final int TOPE_NOTA = 280;
    private static final int TOPE_POR_IP = 8;
    private static final int TOPE_GLOBAL = 40;
    private static final long VENTANA_MS = 10 * 60 * 1000L;

    private final JdbcTemplate jdbc;
    private final ConcurrentHashMap<String, ArrayDeque<Long>> porIp = new ConcurrentHashMap<>();
    private final ArrayDeque<Long> global = new ArrayDeque<>();

    public OpinionController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @PostMapping("/api/atd/opiniones")
    public ResponseEntity<?> recibir(@RequestBody Map<String, Object> cuerpo,
                                     jakarta.servlet.http.HttpServletRequest pedido) {
        String empresa = texto(cuerpo.get("empresa"));
        if (!empresa.isBlank()) {
            return ResponseEntity.ok(Map.of("ok", true));
        }
        if (muySeguido(pedido.getRemoteAddr())) {
            return error(HttpStatus.TOO_MANY_REQUESTS, "Ya llegaron varias opiniones. Espera un momento.");
        }
        String codigo = texto(cuerpo.get("codigo"));
        boolean ejemplo = codigo.equalsIgnoreCase("ejemplo");
        if (!ejemplo && !PATRON_CODIGO.matcher(codigo).matches()) {
            return error(HttpStatus.NOT_FOUND, "Alerta no encontrada");
        }
        Integer causaId = entero(cuerpo.get("causaId"));
        String causaModelo = texto(cuerpo.get("causaModelo"));
        if (causaId == null || causaModelo.isBlank() || causaModelo.length() > 60) {
            return error(HttpStatus.BAD_REQUEST, "Elige otro tipo de causa");
        }
        String nota = texto(cuerpo.get("nota"));
        if (nota.length() > TOPE_NOTA) {
            return error(HttpStatus.BAD_REQUEST, "La nota es demasiado larga");
        }
        Integer modeloId = jdbc.query(
                "SELECT id FROM cat_causa WHERE nombre = ?",
                rs -> rs.next() ? rs.getInt(1) : null, causaModelo);
        Integer sugerida = jdbc.query(
                "SELECT id FROM cat_causa WHERE id = ?",
                rs -> rs.next() ? rs.getInt(1) : null, causaId);
        if (modeloId == null || sugerida == null) {
            return error(HttpStatus.BAD_REQUEST, "Esa causa no está en el listado");
        }
        if (modeloId.equals(sugerida)) {
            return error(HttpStatus.BAD_REQUEST, "Elige un tipo distinto al que asignó el modelo");
        }
        Long id;
        try {
            id = ejemplo
                    ? jdbc.query("""
                            INSERT INTO opinion_causa (alerta_id, causa_modelo, causa_id, nota)
                            VALUES (NULL, ?, ?, NULLIF(?, ''))
                            RETURNING id
                            """, rs -> rs.next() ? rs.getLong(1) : null, causaModelo, causaId, nota)
                    : jdbc.query("""
                            INSERT INTO opinion_causa (alerta_id, causa_modelo, causa_id, nota)
                            SELECT a.id, ?, ?, NULLIF(?, '')
                              FROM alerta a
                             WHERE a.codigo = ?
                            RETURNING id
                            """, rs -> rs.next() ? rs.getLong(1) : null, causaModelo, causaId, nota, codigo);
        } catch (DataIntegrityViolationException e) {
            return error(HttpStatus.BAD_REQUEST, "No se pudo registrar la opinión");
        }
        if (id == null) {
            return error(HttpStatus.NOT_FOUND, "Alerta no encontrada");
        }
        return ResponseEntity.ok(Map.of("ok", true));
    }

    private boolean muySeguido(String ip) {
        long ahora = System.currentTimeMillis();
        ArrayDeque<Long> cola = porIp.computeIfAbsent(ip == null ? "" : ip, k -> new ArrayDeque<>());
        synchronized (global) {
            synchronized (cola) {
                podar(global, ahora);
                podar(cola, ahora);
                if (global.size() >= TOPE_GLOBAL || cola.size() >= TOPE_POR_IP) {
                    return true;
                }
                global.addLast(ahora);
                cola.addLast(ahora);
            }
        }
        return false;
    }

    private static void podar(ArrayDeque<Long> cola, long ahora) {
        while (!cola.isEmpty() && ahora - cola.peekFirst() > VENTANA_MS) {
            cola.removeFirst();
        }
    }

    private static String texto(Object valor) {
        return valor == null ? "" : String.valueOf(valor).trim();
    }

    private static Integer entero(Object valor) {
        if (valor instanceof Number n) {
            return n.intValue();
        }
        if (valor == null) {
            return null;
        }
        try {
            return Integer.valueOf(String.valueOf(valor).trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static ResponseEntity<Map<String, String>> error(HttpStatus estado, String mensaje) {
        return ResponseEntity.status(estado).body(Map.of("error", mensaje));
    }
}
