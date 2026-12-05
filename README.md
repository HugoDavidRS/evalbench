# evalbench

[![CI](https://github.com/HugoDavidRS/evalbench/actions/workflows/ci.yml/badge.svg)](https://github.com/HugoDavidRS/evalbench/actions/workflows/ci.yml)
[![Evaluación](https://github.com/HugoDavidRS/evalbench/actions/workflows/evaluacion.yml/badge.svg)](https://github.com/HugoDavidRS/evalbench/actions/workflows/evaluacion.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![Licencia](https://img.shields.io/badge/licencia-MIT-green)

Banco de evaluación para aplicaciones con LLM. Las pruebas se escriben como **suites en YAML**
(casos, respuestas esperadas y métricas), se corren contra **Gemini** con varias versiones de un
prompt y cada corrida queda en un historial SQLite. Dos corridas se comparan **caso por caso con
pruebas estadísticas** (McNemar exacto e intervalo bootstrap), así que un cambio de prompt que
empeora la calidad se detecta antes de llegar a producción, igual que una prueba unitaria que
falla.

Las respuestas del modelo se graban en **casetes JSONL**: la CI vuelve a correr las suites sin
llamar a la API, sin clave y sin costo, y compara contra una línea base guardada en el repositorio.

![Corrida de la suite de tickets en la terminal](docs/img/corrida-terminal.png)

## Qué resuelve

Cambiar un prompt "para que funcione mejor" suele romper casos que antes salían bien, y nadie lo
nota hasta que un usuario se queja. evalbench convierte esa revisión manual en un proceso
repetible:

1. Se define una suite con casos reales y lo que se espera de cada uno.
2. Se corre la suite con el prompt actual y con el nuevo.
3. `evalbench comparar` dice qué casos se arreglaron, cuáles empeoraron y si la diferencia es
   significativa, y sale con código 1 si hay regresión.

## Resultados reales

Corridas hechas con `gemini-3.1-flash-lite` (temperatura 0) sobre las dos suites del repositorio.
Las respuestas están grabadas en [`casetes/`](casetes), así que cualquiera puede reproducir estas
cifras sin clave de API.

| Suite | Prompt | Casos | Aprobados | Puntaje medio |
| --- | --- | ---: | ---: | ---: |
| tickets-soporte | v1 | 40 | 1 (2.5 %) | 0.644 |
| tickets-soporte | v2 | 40 | 36 (90.0 %) | 0.975 |
| respuestas-politicas | v1 | 15 | 13 (86.7 %) | 0.950 |
| respuestas-politicas | v2 | 15 | 15 (100 %) | 1.000 |

**Por qué v1 reprueba casi todo en tickets.** El prompt v1 solo pide "categoría, prioridad y
pedido" sin decir qué valores son válidos. El modelo responde con etiquetas libres como
`"Facturación y Pagos"` en lugar de `facturacion`, así que la métrica de categoría aprueba solo
el 7.5 % de los casos aunque la clasificación sea razonable. El JSON siempre es válido (100 %), la
prioridad acierta en 65 % y el número de pedido en 85 %. El prompt v2 enumera las categorías y
prioridades permitidas, define cuándo un ticket es urgente y cómo normalizar el número de pedido
(`ped-61234` y `77120` pasan a `PED-61234` y `PED-77120`).

**Los 4 casos que v2 todavía reprueba** son ambiguos de verdad y se dejan en la suite a propósito:

| Caso | Esperado | Respuesta | Comentario |
| --- | --- | --- | --- |
| `factura-rfc` | prioridad `media` | `baja` | Pedir una factura no bloquea al cliente, pero tiene plazo fiscal. |
| `compatibilidad` | prioridad `baja` | `media` | Pregunta previa a la compra. |
| `ingles` | categoría `producto` | `devolucion` | El ticket en inglés menciona devolver el producto defectuoso. |
| `cambiar-tarjeta-guardada` | categoría `facturacion` | `cuenta` | Cambiar la tarjeta guardada está entre ambas categorías. |

**Comparación v1 → v2 en tickets:** +87.5 pp en la tasa de aprobación, +0.331 de puntaje medio
con intervalo de confianza al 95 % de [+0.281, +0.388], 35 casos arreglados, ninguno con
regresión y McNemar p < 0.001. Veredicto: **mejora**.

![Comparación entre v1 y v2](docs/img/comparar-terminal.png)

En la suite de políticas, v1 falla dos preguntas que la política no cubre: no aclara que los
envíos son solo dentro de México ni da el correo de soporte. v2 pide decir explícitamente cuando
la política no cubre algo y ofrecer el contacto, y aprueba los 15 casos, incluida la calificación
del modelo juez.

La latencia p95 alta de la suite de tickets (unos 26 s) se debe a los reintentos por límite de
solicitudes del plan gratuito de Gemini, no al modelo: el runner espera el tiempo que indica la
API antes de reintentar y esa espera cuenta en la latencia del caso.

## Detección de regresiones

Si la nueva versión empeora, `comparar` lo marca y termina con código 1, lo que detiene un
pipeline de CI. Aquí se compara a propósito en sentido inverso (v2 como base y v1 como nueva):

![Regresión detectada](docs/img/regresion-terminal.png)

Se marca **regresión** cuando se cumple cualquiera de estas condiciones:

- la tasa de aprobación cae más de lo tolerado (`--max-caida`, 2 pp por defecto), o
- la caída es significativa según McNemar exacto sobre los casos discordantes (α = 0.05).

Se marca **mejora** cuando la tasa sube y la diferencia es significativa. Todo lo demás es
**sin cambio**. La diferencia de puntaje medio se acompaña de un intervalo bootstrap pareado
(10 000 remuestreos con semilla fija, así que el reporte es reproducible).

## Panel web

`evalbench servir` abre un panel con el historial de cada suite, la tendencia de la tasa de
aprobación por prompt, el detalle de cada corrida y la comparación lado a lado de las salidas.

![Panel con el historial de la suite](docs/img/panel.png)

| Comparación caso por caso | Detalle de una corrida |
| --- | --- |
| ![Comparación en el panel](docs/img/comparar-web.png) | ![Detalle de corrida](docs/img/corrida-web.png) |

El panel también expone una API JSON (`/api/corridas`, `/api/corridas/{id}`, `/api/comparar`)
documentada en `/api/docs`.

## Instalación

Requiere Python 3.11 o superior.

```powershell
git clone https://github.com/HugoDavidRS/evalbench.git
cd evalbench
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

Para correr contra el modelo hace falta una clave de Gemini
([Google AI Studio](https://aistudio.google.com/apikey)). Copia `.env.example` como `.env` y pega
la clave; el archivo está en `.gitignore`. Para reproducir los resultados con los casetes no se
necesita clave.

## Uso

```powershell
# Revisar que las suites sean válidas (no llama al modelo)
evalbench validar suites\tickets-soporte.yaml suites\respuestas-politicas.yaml

# Reproducir los resultados grabados, sin clave
evalbench run suites\tickets-soporte.yaml -p v1 --casete casetes\tickets-soporte.jsonl --modo reproducir
evalbench run suites\tickets-soporte.yaml -p v2 --casete casetes\tickets-soporte.jsonl --modo reproducir
evalbench comparar 1 2

# Correr contra Gemini y grabar las respuestas nuevas en el casete
evalbench run suites\tickets-soporte.yaml -p v2 --casete casetes\tickets-soporte.jsonl --rpm 10

# Historial, detalle y panel
evalbench corridas --suite tickets-soporte
evalbench ver 2
evalbench servir --puerto 8000

# Guardar una corrida como línea base y comparar contra ella
evalbench exportar 2 baselines\tickets-soporte.json
evalbench comparar baselines\tickets-soporte.json 3 --formato md --salida reporte.md
```

| Comando | Qué hace |
| --- | --- |
| `run` | Corre una suite con una versión del prompt, muestra el resumen y lo guarda en el historial. Acepta `--casete`, `--modo grabar/reproducir`, `--concurrencia`, `--rpm`, `--solo`, `--etiqueta`, `--exportar` y `--minimo`. |
| `corridas` | Lista las corridas guardadas. |
| `ver` | Muestra una corrida con todos sus casos reprobados. |
| `comparar` | Compara dos corridas (por número o por archivo JSON). Sale con 1 si hay regresión. |
| `exportar` / `importar` | Pasa corridas entre el historial y archivos JSON. |
| `validar` | Revisa las suites sin llamar al modelo. |
| `servir` | Abre el panel web. |

## Escribir una suite

```yaml
nombre: tickets-soporte
modelo: gemini-3.1-flash-lite
temperatura: 0
salida: json            # pide JSON al modelo
prompts:
  v1: prompts/tickets_v1.txt
  v2: prompts/tickets_v2.txt
metricas:               # se aplican a todos los casos
  - tipo: json_valido
  - tipo: campo_igual
    campo: categoria
casos:
  - id: cobro-doble
    entradas:
      ticket: "Me cobraron dos veces el pedido PED-48213..."
    esperado: {categoria: facturacion, prioridad: alta, pedido: PED-48213}
```

Los prompts son plantillas con variables `{{nombre}}` que se llenan con las `entradas` de cada
caso. Un caso puede definir sus propias `metricas`, que sustituyen a las de la suite.

| Métrica | Aprueba cuando |
| --- | --- |
| `exacto` | la salida es igual al valor esperado (opcionalmente sin distinguir mayúsculas ni acentos) |
| `contiene` / `no_contiene` | incluye los textos indicados (todos o alguno) / ninguno de ellos |
| `regex` | la salida coincide con la expresión regular |
| `json_valido` | la salida es JSON (acepta un bloque de código Markdown) |
| `campo_igual` | un campo del JSON es igual al esperado |
| `numero_cercano` | un número está dentro de la tolerancia |
| `longitud_maxima` | no pasa de cierto número de palabras |
| `juez` | un segundo modelo califica la respuesta de 1 a 5 con una rúbrica y alcanza el umbral |

Un caso aprueba si aprueban todas sus métricas. Su puntaje es el promedio de los puntajes de cada
métrica (el juez aporta su calificación llevada a 0–1), lo que permite ver mejoras parciales
aunque el caso siga reprobando.

## Evaluación en CI

El workflow [`evaluacion.yml`](.github/workflows/evaluacion.yml) corre en cada PR que toca suites,
prompts, casetes o código:

1. Valida la suite.
2. La corre con el casete en modo `reproducir`. Si cambió un prompt o un caso, falta la respuesta
   en el casete y el job falla, salvo que el repositorio tenga el secreto `GEMINI_API_KEY`: en ese
   caso se piden al modelo las respuestas que falten.
3. Compara contra [`baselines/`](baselines), escribe el reporte en el resumen del workflow y falla
   si hay regresión.

El workflow [`ci.yml`](.github/workflows/ci.yml) corre Ruff, mypy en modo estricto y las pruebas
con cobertura mínima de 90 % en Linux y Windows con Python 3.11, 3.12 y 3.13.

## Cómo funciona

```
suites/*.yaml ──> suite.py (pydantic) ──> runner.py ──> providers/
                                             │            ├─ gemini.py   (google-genai)
                                             │            └─ casete.py   (grabar / reproducir)
                                             ▼
                                        metricas.py ──> almacen.py (SQLite) ──> comparar.py
                                                                     │              │
                                                                     ▼              ▼
                                                                  web/ (FastAPI)  reporte.py (Markdown)
```

- **Runner asíncrono** con concurrencia configurable, límite de solicitudes por minuto y
  reintentos con espera exponencial; si la API responde 429 con un tiempo de espera sugerido, se
  respeta ese tiempo.
- **Casetes**: cada solicitud se identifica por el SHA-256 de su contenido (modelo, prompt ya
  renderizado y parámetros). Si cambia el prompt cambia la llave, así que nunca se reutiliza una
  respuesta que no corresponde. Las llamadas al juez también se graban.
- **Historial** en SQLite con las salidas completas, métricas por caso, latencia y tokens.
- **Estadística**: McNemar exacto (binomial sobre los casos discordantes) y bootstrap pareado del
  puntaje, implementados sin dependencias externas.

## Desarrollo

```powershell
pip install -e . --group dev
ruff check .
ruff format --check .
mypy
pytest --cov
```

92 pruebas con cobertura de 99 %. Las pruebas usan un proveedor falso y no llaman a la API.

## Licencia

MIT. Consulta [LICENSE](LICENSE).
