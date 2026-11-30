# Arquitectura del motor IA de alertas tempranas (GFP Subnacional)

Documento vivo del servicio `ml-service/` (perfil Docker `ia-engine`). Complementa el
README del ATD: aquí están las fórmulas, las fuentes y las decisiones de diseño. Hablo en
primera persona porque este motor lo armé yo (Favio Campos Rivera) para el trabajo de GFP
Subnacional en las ACR de Loreto, San Martín y Cusco.

## 1. Qué problema resuelvo

Hoy el visor clasifica alertas que **ya publicó GeoBosques** (MINAM/PNCB). Eso está bien
para el reporte oficial, pero nos deja ciegos a tres cosas:

1. Pérdidas chicas o recientes que el sistema nacional todavía no marcó.
2. Dragado aluvial en el cauce (el Nanay no pierde “bosque” cuando una draga remueve
   sedimento: el agua se pone turbia y aparecen pozas).
3. Una segunda opinión cuantitativa sobre la causa, que el especialista pueda aceptar o
   rechazar sin que yo diga que “el sistema detecta deforestación”.

El motor tiene dos puertas:

| Endpoint | Rol |
|---|---|
| `POST /api/v1/classify-alert` | Lee el par T1/T2 de una alerta existente y sugiere clase, causa y confianza. |
| `POST /api/v1/detect-independent` | Busca candidatas propias dentro de un ACR (`origen = IA_PROPIA`). |

Ninguna de las dos escribe en `alerta.estado` ni en `alerta.causa_id`. La decisión sigue
siendo del especialista.

## 2. Fuentes que leí (y qué me quedo de cada una)

Descargadas con `python scripts/fetch_papers.py` → `papers/` (PDF) y `papers/texto/`.

### Segmentación y dominio

- **Panuntun et al. (ACRS 2023, arXiv:2406.14220).** U-Net, LinkNet, FPN, PSPNet sobre
  multi/hiperespectral. LinkNet llega a IoU ≈ 0,92; el multispectral gana (IoU 0,993,
  F1 0,997 en su set). Me quedo con **U-Net / LinkNet / DeepLabV3+** intercambiables via
  `segmentation-models-pytorch`.
- **Liu et al. (CASID, arXiv:2610.21238).** El clima abre un *domain gap*: un modelo
  entrenado fuera de la selva tropical se cae en TroRf. Por eso **afino y valido en Loreto**,
  no en un dataset genérico de Europa o China.
- **Leonhardt et al. (LC-SLab, arXiv:2509.15868).** Con etiquetas ralas, agregar a nivel de
  objeto (MMU) reduce la fragmentación. Mi MMU de **0,5 ha (= 50 píxeles de 10 m)** es esa
  idea, aplicada después de la red.
- **Cui et al. (ELDOR, arXiv:2605.15397).** Benchmark UAV de minería ilegal en Madre de Dios.
  A 10 m de Sentinel-2 **no veo** dragas ni *sluices*; veo el patrón de pozas + relave +
  turbidez. ELDOR me recuerda el techo: mIoU global ~0,31–0,44 en clases finas. No cito
  accuracy del sistema ATD.

### Nubes, super-resolución y espectro

- **Georgakis et al. (arXiv:2608.24715)** y **Retnanto et al. (Sen4x, arXiv:2505.24799).**
  Super-resolución de máscaras y de Sentinel-2: útil a futuro, no en la primera versión.
  Hoy dilato la SCL (clases 3, 8, 9, 10) tres píxeles.
- **Chin (SSRON, arXiv:2609.35410).** Super-resolución espectral a hiperespectral: pista
  para turbidez fina; no la uso todavía.

### Alertas operativas (fuera de arXiv)

- **Reiche et al. 2021 (RADD).** Sentinel-1, actualización bayesiana, umbrales 0,75 / 0,85 /
  0,975, ventana 90 días, MMU 0,2 ha. Falsas alertas en pantanos. Yo uso S1 como **evidencia
  de apoyo** (Δσ VH ≤ −1 dB tras restar el anillo), no como alerta sola.
- **Reiche et al. 2024 (ERL 19 054011).** Reglas de alertas integradas.
- **Vargas et al. 2019 (ERC 1 121002).** GeoBosques: Landsat + mezcla espectral. Es la
  fuente oficial que alimenta nuestra bandeja.
- **McCallum et al. 2023 (MDPI).** ResNet18 de dos cabezas (binaria + causa) con mapa de
  oclusión. Ya corre en `scripts/red_mccallum/` y escribe `propuestas.json`. El motor nuevo
  **no la reemplaza**: convive (visor muestra ambas).
- **MAAP #233 / #247 (ACCA, 2025–2026).** En el Nanay: 841–1076 dragas registradas; en
  2025–2026 ya hay pérdida ribereña asociada. Eso fija el AOI de prueba
  `[-73.65, -3.95, -73.35, -3.65]` y la clase 3 (minería/dragas).

## 3. Entrada satelital

### Catálogos y reflectancia

Sentinel-2 L2A. Planetary Computer firma con SAS; Earth Search (Element84) es el mismo
producto que ya usa el visor Java (`SentinelCatalogo`).

**Trampa del BOA_ADD_OFFSET.** Desde la línea base 04.00, ESA suma 1000 a los DN
(`BOA_ADD_OFFSET = −1000`). Earth Search ya restó ese offset en sus COG y lo marca con
`earthsearch:boa_offset_applied`, pero su `raster:bands` sigue declarando `offset: -0.1`.
En la misma escena medí `DN_PC − DN_ES = 1000` exactos (B04, B08, B11). Por eso en
`src/data/escenas.py` la marca `earthsearch:boa_offset_applied` va **antes** de leer
`raster:bands`.

\[
\rho = \mathrm{DN}\cdot 10^{-4} + b,\qquad
b = \begin{cases}
0 & \text{si Earth Search ya restó el offset}\\
-0.1 & \text{si baseline}\ge 4.00\text{ (Planetary Computer)}\\
0 & \text{si baseline}<4.00
\end{cases}
\]

### Par T1 / T2

Misma regla que `ParSentinel` en Java: nubes de escena ≤ 30 %; antes = 75…8 días previos;
después = día de detección … +25 días. Gana la menos nubosa y, a igualdad, la más cercana.
Así la IA mira el mismo par que el especialista tiene en pantalla.

Para el AOI de Nanay uso dos ventanas de vaciante (julio–setiembre) de años seguidos, para
que el nivel del río sea comparable y una playa que emerge no se lea como pérdida.

### Bandas e índices

B02, B03, B04, B08 (10 m) + B11, B12 remuestreadas a 10 m + SCL. Índices:

\[
\begin{aligned}
\mathrm{NDVI} &= \frac{\rho_8-\rho_4}{\rho_8+\rho_4},&
\mathrm{NDWI} &= \frac{\rho_3-\rho_8}{\rho_3+\rho_8},&
\mathrm{MNDWI} &= \frac{\rho_3-\rho_{11}}{\rho_3+\rho_{11}},\\
\mathrm{NBR} &= \frac{\rho_8-\rho_{12}}{\rho_8+\rho_{12}},&
\mathrm{BSI} &= \frac{(\rho_{11}+\rho_4)-(\rho_8+\rho_2)}{(\rho_{11}+\rho_4)+(\rho_8+\rho_2)}.
\end{aligned}
\]

El compuesto es la **mediana** por píxel de las fechas limpias (SCL dilatado). Con \(n\)
fechas tolera hasta \(\lceil n/2\rceil-1\) contaminadas sin moverse.

## 4. Índice de dinámica fluvial (fórmula nueva)

En Loreto el río se come orillas, abre playas y llena aguajales. Si enseño a la red que eso
es “deforestación”, aprende basura. Defino

\[
\Phi(x) = 1 - \bigl(1 - 4\,o(x)\,(1-o(x))\bigr)\,\bigl(1 - e^{-d(x)/\lambda}\bigr),
\]

donde \(o(x)\in[0,1]\) es la ocurrencia de agua 1984–2021 (JRC Global Surface Water,
Pekel et al. 2016) y \(d(x)\) la distancia en metros al agua permanente (\(o\ge 0{,}9\)).
\(4o(1-o)\) es la varianza de Bernoulli normalizada: 1 donde el agua va y viene (\(o=0{,}5\))
y 0 donde siempre o nunca hubo agua. \(\Phi\) es el “o” probabilístico de estacionalidad y
cercanía al cauce. Si \(\Phi>\phi_{\max}\) (0,60) y el píxel perdió NDVI, lo dejo **sin
etiqueta** (255), no como clase 2.

## 5. Etiquetas débiles y verdad de campo

Reglas (ver `configs/loreto_config.yaml`):

| Clase | Regla |
|---|---|
| 0 Bosque | NDVI ≥ 0,65 y MNDWI ≤ −0,30 |
| 1 Agua | MNDWI ≥ 0,10 y NDVI ≤ 0,20 |
| 2 Suelo / deforestación | NDVI bajo + BSI alto, o bosque en T1 con ΔNDVI y ΔNBR ≤ −0,25 |
| 3 Minería / dragas | poza aislada cerca del río + relave, o turbidez anómala del rojo en el cauce |
| 255 Ignorar | nubes, Φ alto en pérdida, o sin dato |

Turbidez: \(z = (\rho_4 - \mathrm{med})/(1{,}4826\cdot\mathrm{MAD})\) sobre el propio río.
En el Nanay (aguas negras) el rojo de fondo es ~0,01–0,03; un dragado lo sube.

Validación **por bloques espaciales** (Roberts et al. 2017): si mezclo píxeles vecinos entre
train y val, la autocorrelación hace trampa.

La verdad de campo sale de `training/export_from_db.py`: 315 alertas validadas del ATD
(producción). Peso 2 si hay `foto_campo`, 1 si solo gabinete. En Loreto “Natural” →
cambio fluvial; en San Martín/Cusco → “Natural no fluvial”.

## 6. Red y pérdidas

\[
\mathcal{L} = \lambda_D\,\mathcal{L}_{\mathrm{Dice}} + \lambda_F\,\mathcal{L}_{\mathrm{Focal}}
\]

\[
\mathcal{L}_{\mathrm{Dice}} = 1 - \frac{1}{K}\sum_k\frac{2\sum_i p_{ik}g_{ik}}{\sum_i p_{ik}+\sum_i g_{ik}},\qquad
\mathcal{L}_{\mathrm{Focal}} = -\frac{1}{N}\sum_i (1-p_{i,y_i})^\gamma\log p_{i,y_i}.
\]

Dice no se deja aplastar por el bosque (>90 % de los píxeles); Focal (Lin et al. 2017)
concentra el gradiente en bordes y clases raras. Píxeles 255 no cuentan.

Métricas: IoU, F1, mIoU. Para proporciones reporto el intervalo de Wilson al 95 %:

\[
\frac{\hat p + \frac{z^2}{2n} \pm z\sqrt{\frac{\hat p(1-\hat p)}{n}+\frac{z^2}{4n^2}}}{1+\frac{z^2}{n}},\quad z=1{,}96.
\]

## 7. Inferencia y alertas propias

Ventana deslizante con mezcla de Hann:

\[
p(x)=\frac{\sum_t w_t(x)\,p_t(x)}{\sum_t w_t(x)},\qquad
w(u,v)=\sin^2\!\frac{\pi(u+\tfrac12)}{L}\sin^2\!\frac{\pi(v+\tfrac12)}{L}.
\]

Cambio:

\[
P_c(x)=p_1(\mathrm{bosque}\mid x)\cdot\bigl(p_2(\mathrm{suelo}\mid x)+p_2(\mathrm{minería}\mid x)\bigr).
\]

Si las dos clasificaciones fueran independientes, \(P_c\) es la probabilidad de la
transición; con errores \(e_1,e_2\), el error del cambio crece como \(1-(1-e_1)(1-e_2)\).
Por eso pido confianza en las dos fechas. Manchas &lt; 0,5 ha se descartan. Área geodésica
sobre WGS84 (no sobre el plano UTM).

Forma (trochas): ancho equivalente \(w=2A/P\), elongación \(\Lambda=P^2/(4\pi A)\).

## 8. Sugerencia de causa (classify-alert)

Evidencia por polígono: ΔNDVI, ΔNBR, Δagua, Φ, turbidez, pozas nuevas, \(w\), Λ, y si hay
modelo las \(p_k\) de la red. Fusión por log-odds:

\[
\operatorname{logit} P = \tfrac12\operatorname{logit} P_{\mathrm{esp}} + \tfrac12\operatorname{logit} P_{\mathrm{red}},
\]

con \(P_{\mathrm{esp}}=\sigma(-(\Delta\mathrm{NDVI}+0{,}15)/0{,}05)\) y
\(P_{\mathrm{red}}=p_1(\mathrm{bosque})\,(1-p_2(\mathrm{bosque}))\).

Causa: softmax de puntajes lineales (minería, agricultura, trocha, fluvial). Si existe
`models/fusion.joblib` (salida de `train_model.py`), la pérdida sí/no y río vs gente salen
del calibrador; el resto queda marcado como heurístico. **Nunca** presento esa confianza
como accuracy del sistema ATD.

Mapeo a `cat_causa`: Minería → 6, Agricultura → 1, Trocha → 10 (Transporte), Fluvial → 14,
Sin pérdida → 99.

## 9. Integración con el ATD Java

- Tablas nuevas (`V12__motor_ia.sql`): `sugerencia_ia`, `candidata_ia`.
- Cliente `pe.gfp.atd.ia.MotorIa`; endpoints bajo `/api/atd/ia/**` y
  `/api/atd/alertas/{codigo}/ia` (solo con sesión).
- Feature flag `ATD_IA_URL` vacío = apagado (así queda en Render free).
- Cron `ATD_IA_CRON=-` por defecto.
- El visor muestra la sugerencia IA junto a `propuestas.json` y una bandeja aparte de
  candidatas propias. Confirmar/descartar **no** suma a los KPI oficiales.

## 10. Cómo correrlo

```text
cd atd-service/ml-service
# venv ya creado con uv; o: uv venv .venv --python 3.12 && uv pip install ...
python scripts/fetch_papers.py
python -m src.data.download_sentinel --periodo T1 T2
python -m src.preprocessing.cloud_and_indices
python -m src.preprocessing.fluvial
python -m src.data.weak_labels
python -m src.training.train
python -m src.inference.generate_alerts
python training/export_from_db.py --api https://acr-atd.onrender.com/api/atd
python training/train_model.py --solo-calibrador --max 80
uvicorn app.main:app --port 8000
```

Docker local: `docker compose --profile ia up -d --build` y
`ATD_IA_URL=http://ia-engine:8000` en el servicio `api`.

## 11. Límites honestos

- Sin red entrenada, classify-alert sigue trabajando con evidencia espectral; lo aviso.
- Render free (512 MB) no corre PyTorch: en producción el motor queda apagado hasta tener
  un servicio aparte.
- ELDOR y CASID muestran que el techo en clases finas y en dominio tropical es bajo: este
  motor **propone**, no sustituye al especialista.
- Las candidatas `IA_PROPIA` viven fuera de `alerta` a propósito.
