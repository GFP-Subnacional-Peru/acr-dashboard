# Motor IA (`ia-engine`)

Servicio FastAPI que acompaña al ATD Java. Ver [`ARCHITECTURE.md`](ARCHITECTURE.md).

```powershell
# Desde esta carpeta, con el .venv ya creado:
.\.venv\Scripts\python.exe -m src.data.download_sentinel --periodo T1 T2
.\.venv\Scripts\python.exe -m src.preprocessing.cloud_and_indices
.\.venv\Scripts\python.exe -m src.preprocessing.fluvial
.\.venv\Scripts\python.exe -m src.data.weak_labels
.\.venv\Scripts\python.exe -m src.training.train
.\.venv\Scripts\python.exe -m src.inference.generate_alerts
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Endpoints: `GET /salud`, `POST /api/v1/classify-alert`, `POST /api/v1/detect-independent`.
Si `ATD_IA_TOKEN` está definido, hay que mandar la cabecera `X-ATD-IA-Token`.
