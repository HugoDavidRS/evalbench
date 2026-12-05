# evalbench

Banco de evaluación para aplicaciones con LLM. Las pruebas se escriben como **suites en YAML**
(casos, respuestas esperadas y métricas), se corren contra **Gemini** con varias versiones de un
prompt y cada corrida queda en un historial SQLite. Dos corridas se comparan **caso por caso con
pruebas estadísticas** (McNemar exacto e intervalo bootstrap) para detectar regresiones.

Las respuestas del modelo se pueden grabar en **casetes JSONL** para volver a correr una suite sin
llamar a la API.

## Instalación

Requiere Python 3.11 o superior.

```powershell
git clone https://github.com/HugoDavidRS/evalbench.git
cd evalbench
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

Copia `.env.example` como `.env` y pega tu clave de Gemini
([Google AI Studio](https://aistudio.google.com/apikey)). El archivo está en `.gitignore`.

## Uso

```powershell
evalbench validar suites\tickets-soporte.yaml
evalbench run suites\tickets-soporte.yaml -p v2 --casete casetes\tickets-soporte.jsonl --rpm 10
evalbench corridas --suite tickets-soporte
evalbench ver 1
evalbench exportar 1 base.json
evalbench servir --puerto 8000
evalbench comparar base.json 2 --formato md --salida reporte.md
```

| Comando | Qué hace |
| --- | --- |
| `run` | Corre una suite con una versión del prompt y guarda el resultado en el historial. |
| `corridas` | Lista las corridas guardadas. |
| `ver` | Muestra una corrida con todos sus casos reprobados. |
| `exportar` / `importar` | Pasa corridas entre el historial y archivos JSON. |
| `comparar` | Compara dos corridas (por número o por archivo JSON). Sale con 1 si hay regresión. |
| `validar` | Revisa las suites sin llamar al modelo. |
| `servir` | Abre el panel web con el historial, la tendencia y la comparación de salidas. |

## Comparar versiones

Se marca **regresión** si la tasa de aprobación cae más de lo tolerado (`--max-caida`, 2 pp por
defecto) o si la caída es significativa según McNemar exacto sobre los casos discordantes. La
diferencia de puntaje medio se reporta con un intervalo bootstrap pareado al 95 %.

## Escribir una suite

```yaml
nombre: tickets-soporte
modelo: gemini-3.1-flash-lite
temperatura: 0
salida: json
prompts:
  v1: prompts/tickets_v1.txt
  v2: prompts/tickets_v2.txt
metricas:
  - tipo: json_valido
  - tipo: campo_igual
    campo: categoria
casos:
  - id: cobro-doble
    entradas:
      ticket: "Me cobraron dos veces el pedido PED-48213..."
    esperado: {categoria: facturacion, prioridad: alta, pedido: PED-48213}
```

Métricas disponibles: `exacto`, `contiene`, `no_contiene`, `regex`, `json_valido`, `campo_igual`,
`numero_cercano`, `longitud_maxima` y `juez` (un segundo modelo califica la respuesta con una
rúbrica).

## Desarrollo

```powershell
pip install -e . --group dev
ruff check .
mypy
pytest --cov
```

## Licencia

MIT.
