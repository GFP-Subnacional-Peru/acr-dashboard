package pe.gfp.atd.ia;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/**
 * Cliente HTTP del motor IA (servicio ia-engine, FastAPI). Con atd.ia.url vacío el motor
 * queda apagado y el visor no muestra nada de IA.
 */
@Service
public class MotorIa {

    private final String url;
    private final String token;
    private final ObjectMapper json;
    private final HttpClient http = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(5))
            .build();

    public MotorIa(@Value("${atd.ia.url:}") String url, @Value("${atd.ia.token:}") String token, ObjectMapper json) {
        this.url = url == null ? "" : url.trim().replaceAll("/+$", "");
        this.token = token == null ? "" : token.trim();
        this.json = json;
    }

    public boolean activo() {
        return !url.isBlank();
    }

    public JsonNode salud() {
        return enviar("GET", "/salud", null, Duration.ofSeconds(5));
    }

    /** Lee el par T1/T2 de la alerta; puede tardar porque el motor baja las bandas en el momento. */
    public JsonNode clasificar(JsonNode cuerpo) {
        return enviar("POST", "/api/v1/classify-alert", cuerpo, Duration.ofSeconds(150));
    }

    public JsonNode lanzarDeteccion(JsonNode cuerpo) {
        return enviar("POST", "/api/v1/detect-independent", cuerpo, Duration.ofSeconds(30));
    }

    public JsonNode trabajo(String id) {
        return enviar("GET", "/api/v1/detect-independent/" + id, null, Duration.ofSeconds(30));
    }

    private JsonNode enviar(String metodo, String ruta, JsonNode cuerpo, Duration espera) {
        if (!activo()) {
            throw new MotorIaError(503, "Motor IA apagado");
        }
        try {
            HttpRequest.Builder b = HttpRequest.newBuilder(URI.create(url + ruta))
                    .timeout(espera)
                    .header("Accept", "application/json")
                    .header("User-Agent", "gfp-atd/1.0");
            if (!token.isBlank()) {
                b.header("X-ATD-IA-Token", token);
            }
            if (cuerpo == null) {
                b.method(metodo, HttpRequest.BodyPublishers.noBody());
            } else {
                b.header("Content-Type", "application/json")
                        .method(metodo, HttpRequest.BodyPublishers.ofString(json.writeValueAsString(cuerpo)));
            }
            HttpResponse<String> r = http.send(b.build(), HttpResponse.BodyHandlers.ofString());
            if (r.statusCode() >= 400) {
                throw new MotorIaError(r.statusCode(), detalle(r.body()));
            }
            return json.readTree(r.body());
        } catch (IOException e) {
            throw new MotorIaError(502, "El motor IA no respondió");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new MotorIaError(502, "Llamada al motor IA interrumpida");
        }
    }

    private String detalle(String cuerpo) {
        try {
            JsonNode n = json.readTree(cuerpo);
            JsonNode d = n.path("detail");
            return d.isTextual() ? d.asText() : "El motor IA rechazó la solicitud";
        } catch (IOException e) {
            return "El motor IA rechazó la solicitud";
        }
    }

    /** Error del motor con el estado HTTP que conviene devolverle al visor. */
    public static final class MotorIaError extends RuntimeException {
        private final int estado;

        public MotorIaError(int estado, String mensaje) {
            super(mensaje);
            this.estado = estado;
        }

        public int estado() {
            return estado;
        }
    }
}
