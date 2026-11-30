SET search_path = atd, public;

-- Lectura del motor IA para una alerta oficial. No toca alerta.estado ni alerta.causa_id:
-- la clasificación sigue siendo del especialista.
CREATE TABLE sugerencia_ia (
    alerta_id       BIGINT        PRIMARY KEY REFERENCES alerta (id) ON DELETE CASCADE,
    clase           VARCHAR(40)   NOT NULL,
    causa           VARCHAR(60),
    causa_id        SMALLINT      REFERENCES cat_causa (id),
    confianza       NUMERIC(5, 1) NOT NULL,
    nivel           VARCHAR(10)   NOT NULL,
    calibrado       BOOLEAN       NOT NULL DEFAULT FALSE,
    escena_antes    VARCHAR(200),
    escena_despues  VARCHAR(200),
    respuesta       JSONB         NOT NULL,
    creado_en       TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- Polígonos que el motor encontró por su cuenta (origen IA_PROPIA). Viven fuera de alerta
-- para no sumar en los indicadores oficiales mientras nadie los revise.
CREATE TABLE candidata_ia (
    id              BIGSERIAL      PRIMARY KEY,
    codigo          VARCHAR(40)    NOT NULL UNIQUE,          -- IA-3F9A1C-0001
    acr_codigo      VARCHAR(20)    REFERENCES territorio (codigo),
    origen          VARCHAR(12)    NOT NULL DEFAULT 'IA_PROPIA' CHECK (origen IN ('IA_PROPIA')),
    tipo            VARCHAR(60)    NOT NULL,
    superficie_ha   NUMERIC(12, 4) NOT NULL,
    probabilidad    NUMERIC(4, 3),
    t1              VARCHAR(30),
    t2              VARCHAR(30),
    alerta_codigo   VARCHAR(30),                             -- alerta GeoBosques que la cubre, si existe
    propiedades     JSONB          NOT NULL,
    geom            geometry(MultiPolygon, 4326) NOT NULL,
    centroide       geometry(Point, 4326)        NOT NULL,
    estado          VARCHAR(12)    NOT NULL DEFAULT 'candidata'
                    CHECK (estado IN ('candidata', 'confirmada', 'descartada')),
    revisado_por    VARCHAR(80),
    revisado_en     TIMESTAMPTZ,
    nota            VARCHAR(250),
    trabajo         VARCHAR(40),
    creado_en       TIMESTAMPTZ    NOT NULL DEFAULT now()
);
CREATE INDEX candidata_ia_geom_gix ON candidata_ia USING GIST (geom);
CREATE INDEX candidata_ia_acr_ix ON candidata_ia (acr_codigo, estado);
