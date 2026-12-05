# Cambios

El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto usa
[versionado semántico](https://semver.org/lang/es/).

## [1.0.0] - 2026-12-05

### Agregado
- Casetes con las respuestas reales de `gemini-3.1-flash-lite` para las dos suites y líneas base
  en `baselines/`.
- Workflow `evaluacion.yml`: reproduce las suites con los casetes, compara contra la línea base,
  publica el reporte en el resumen del workflow y falla si hay regresión.
- README con resultados reales, capturas de la terminal y del panel, y guía de suites y métricas.

### Cambiado
- El reporte en Markdown expresa la caída tolerada en puntos porcentuales.

## [0.3.0] - 2026-12-05

### Agregado
- Panel web con FastAPI y Jinja2: historial por suite, gráfica de tendencia en SVG, detalle de
  corrida con filtro de casos y comparación lado a lado de las salidas.
- API JSON (`/api/corridas`, `/api/corridas/{id}`, `/api/comparar`) documentada en `/api/docs`.
- Comando `servir`.

## [0.2.0] - 2026-12-05

### Agregado
- Comparación caso por caso entre dos corridas: casos arreglados y con regresión, McNemar exacto
  e intervalo bootstrap pareado del puntaje.
- Comando `comparar` con salida en texto o Markdown; sale con código 1 si hay regresión.
- Reportes en Markdown de una corrida y de una comparación.

## [0.1.0] - 2026-12-05

### Agregado
- Suites en YAML validadas con pydantic, con prompts versionados y plantillas `{{variable}}`.
- Métricas: `exacto`, `contiene`, `no_contiene`, `regex`, `json_valido`, `campo_igual`,
  `numero_cercano`, `longitud_maxima` y `juez` (modelo que califica con una rúbrica).
- Proveedor de Gemini con `google-genai` y casetes JSONL para grabar y reproducir respuestas.
- Runner asíncrono con concurrencia, límite de solicitudes por minuto y reintentos.
- Historial en SQLite y comandos `run`, `corridas`, `ver`, `exportar`, `importar` y `validar`.
- Suites de ejemplo: triaje de tickets de soporte y respuestas basadas en políticas.

[1.0.0]: https://github.com/HugoDavidRS/evalbench/compare/v0.3.0...v1.0.0
[0.3.0]: https://github.com/HugoDavidRS/evalbench/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/HugoDavidRS/evalbench/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/HugoDavidRS/evalbench/releases/tag/v0.1.0
