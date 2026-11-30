# Motor IA (CPU). En local: docker compose up ia-engine
# Render free (512 MB) no lo aguanta: dejar ATD_IA_URL vacío en producción hasta tener un servicio aparte.
FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        libexpat1 libgdal34 libgeos-c1v5 libproj25 libspatialite8 \
        libsqlite3-0 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY configs configs
COPY src src
COPY app app
COPY training training
COPY scripts scripts

ENV PYTHONUNBUFFERED=1 \
    ATD_IA_CONFIG=/app/configs/loreto_config.yaml \
    ATD_IA_MODELO=/app/models/checkpoints/mejor.pt \
    ATD_IA_CALIBRADOR=/app/models/fusion.joblib

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/salud || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
