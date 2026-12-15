SET search_path = atd, public;

-- Una sugerencia sobre el ejemplo de la página no corresponde a una alerta concreta.
ALTER TABLE opinion_causa ALTER COLUMN alerta_id DROP NOT NULL;
