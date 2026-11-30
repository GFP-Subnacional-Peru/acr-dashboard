package pe.gfp.atd.ia;

import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;

/**
 * Búsqueda periódica de candidatas propias en las ACR de una región. Apagada por defecto
 * (atd.ia.cron = "-"); se enciende con ATD_IA_CRON, p. ej. "0 0 5 * * MON" para los lunes.
 */
@Configuration
@EnableScheduling
public class IaProgramada {

    private static final Logger log = LoggerFactory.getLogger(IaProgramada.class);

    private final JdbcTemplate jdbc;
    private final MotorIa motor;
    private final ImportadorIa importador;
    private final String region;
    private final int dias;
    private final boolean sentinel1;

    public IaProgramada(JdbcTemplate jdbc, MotorIa motor, ImportadorIa importador,
                        @Value("${atd.ia.region:loreto}") String region,
                        @Value("${atd.ia.dias:30}") int dias,
                        @Value("${atd.ia.sentinel1:false}") boolean sentinel1) {
        this.jdbc = jdbc;
        this.motor = motor;
        this.importador = importador;
        this.region = region;
        this.dias = dias;
        this.sentinel1 = sentinel1;
    }

    @Scheduled(cron = "${atd.ia.cron:-}", zone = "America/Lima")
    public void buscar() {
        if (!motor.activo()) {
            return;
        }
        LocalDate hasta = LocalDate.now(ZoneId.of("America/Lima"));
        LocalDate desde = hasta.minusDays(dias);
        List<String> acrs = jdbc.queryForList("""
                SELECT t.codigo FROM territorio t JOIN region r ON r.id = t.region_id
                 WHERE t.tipo = 'ACR' AND r.codigo = ? AND t.geom IS NOT NULL ORDER BY t.codigo
                """, String.class, region);
        for (String acr : acrs) {
            try {
                importador.lanzar(acr, desde, hasta, sentinel1);
            } catch (RuntimeException e) {
                log.warn("Motor IA no lanzó {}: {}", acr, e.getMessage());
            }
        }
    }
}
