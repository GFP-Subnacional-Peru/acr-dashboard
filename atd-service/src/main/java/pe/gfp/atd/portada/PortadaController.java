package pe.gfp.atd.portada;

import org.springframework.core.io.ClassPathResource;
import org.springframework.core.io.Resource;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;

/**
 * La raíz del servicio de alertas es la portada pública.
 * El visor de clasificación sigue en /index.html.
 */
@Controller
public class PortadaController {

    private static final MediaType HTML = MediaType.parseMediaType("text/html;charset=UTF-8");

    @GetMapping("/")
    public ResponseEntity<Resource> portada() {
        return ResponseEntity.ok()
                .contentType(HTML)
                .body(new ClassPathResource("static/portada.html"));
    }
}
