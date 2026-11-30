# Alertas Tempranas de Deforestación (ATD)

Soy **Favio Campos Rivera**, especialista en SIG y teledetección de GFP Subnacional. Este repositorio es
el visor y el servicio con los que reviso, una por una, las alertas de deforestación que
ya publicó GeoBosques (MINAM/PNCB) sobre las Áreas de Conservación Regional y su zona de
influencia. No invento el polígono: lo trae el MINAM. Yo (o el especialista de turno)
miro el par Sentinel-2, decido la causa y dejo constancia.

Desde 2026 el mismo repo carga un **motor IA propio** (`ml-service/`) que propone —nunca
impone— una lectura del par y, si lo pido, busca candidatas propias. El detalle científico
está en [`ml-service/ARCHITECTURE.md`](ml-service/ARCHITECTURE.md).

## Qué hace y qué no hace

| Sí | No |
|---|---|
| Lista alertas oficiales por ACR, mes y ámbito | Decir “el sistema detecta deforestación” |
| Guarda la clasificación del especialista | Reemplazar al especialista con una red |
| Muestra propuesta ResNet18 (`propuestas.json`) y sugerencia del motor IA | Meter candidatas IA en los KPI oficiales sin revisión |
| Genera el PDF de fotointerpretación | Afirmar un accuracy global no medido |

## Stack

- **API y visor:** Spring Boot 3.4, Java 21, Spring Security (form login + CSRF), JdbcTemplate.
- **Base:** PostGIS 16, esquema Flyway `atd` (V1…V12).
- **Evidencia:** Sentinel-2 L2A vía Earth Search (Element84) + TiTiler; fallback Esri.
- **Motor IA (opcional):** FastAPI + PyTorch CPU en `ml-service/`, perfil Docker `ia`.

## Cómo lo corro en local

```powershell
cd atd-service
docker compose up -d --build          # PostGIS :5433 + API :8081
# Con motor IA (necesita models/checkpoints/mejor.pt):
# $env:ATD_IA_URL = "http://ia-engine:8000"
# docker compose --profile ia up -d --build
```

Usuarios del visor: variables `ATD_USUARIO_*` / `ATD_CLAVE_*` en `atd-service/.env`
(nunca en el repo). Sin clave, nadie entra.

## Cómo generamos alertas propias (GFP Subnacional)

GeoBosques sigue siendo la fuente oficial. Además yo puedo:

1. **Sugerir causa** sobre una alerta ya publicada (`POST /api/v1/classify-alert`):
   el motor lee el mismo par T1/T2 del visor, calcula ΔNDVI, ΔNBR, el índice fluvial
   \(\Phi\), turbidez, forma del polígono y, si hay red, las probabilidades de
   segmentación. Fusiona por log-odds y propone clase / causa / confianza.
2. **Buscar candidatas** dentro de un ACR (`POST /api/v1/detect-independent`):
   compuesto Sentinel-2 en T1 y T2, red de segmentación, transición
   \(P_c = p_1(\mathrm{bosque})\cdot(p_2(\mathrm{suelo})+p_2(\mathrm{minería}))\),
   MMU 0,5 ha, origen `IA_PROPIA`. Opcionalmente Sentinel-1 RTC como respaldo.
3. **Aprender del histórico:** las 315 alertas ya validadas alimentan
   `training/export_from_db.py` y `training/train_model.py` (Dice+Focal + calibrador).

Las candidatas viven en `candidata_ia` (migración V12), **fuera** de la tabla `alerta`,
para no contaminar los indicadores mientras nadie las revise.

### Fórmulas que uso (resumen)

Índice fluvial (playas, aguajales, orillas):

\[
\Phi(x)=1-\bigl(1-4o(x)(1-o(x))\bigr)\bigl(1-e^{-d(x)/\lambda}\bigr)
\]

Pérdida Dice + Focal, IoU / F1, mezcla de Hann en la ventana deslizante, área geodésica
WGS84 y ancho equivalente \(w=2A/P\) para trochas. Todo desarrollado en
`ARCHITECTURE.md`.

## Despliegue

- **Producción ATD:** Render (`acr-atd`), root `atd-service/`. En free (512 MB) dejo
  `ATD_IA_URL` vacío: el motor queda apagado y el visor no muestra nada de IA.
- Tras un deploy: Manual Deploy + Ctrl+F5 en el visor.
- Este directorio se espeja también a los repos `alertas-tempranas` (personal e
  institucional) cuando lo indico explícitamente.

## Licencia y datos

Código del servicio: uso interno GFP Subnacional / ACR. Los PDF de papers en
`ml-service/papers/` no se versionan (solo el índice `fuentes.json`). Las alertas y las
hectáreas que ves en pantalla son las de la GDB / GeoBosques, no inventadas.
