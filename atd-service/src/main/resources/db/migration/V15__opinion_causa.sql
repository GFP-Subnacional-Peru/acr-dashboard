SET search_path = atd, public;

-- Opinión pública sobre la causa que asignó el modelo. No toca alerta.estado ni alerta.causa_id.
CREATE TABLE opinion_causa (
    id            BIGSERIAL     PRIMARY KEY,
    alerta_id     BIGINT        NOT NULL REFERENCES alerta (id) ON DELETE CASCADE,
    causa_modelo  VARCHAR(60)   NOT NULL,
    causa_id      SMALLINT      NOT NULL REFERENCES cat_causa (id),
    nota          VARCHAR(280),
    recibida_en   TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE INDEX opinion_causa_alerta_idx ON opinion_causa (alerta_id);
