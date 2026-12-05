"""Reportes en Markdown (para el resumen de GitHub Actions o un PR)."""

from __future__ import annotations

from evalbench.comparar import Comparacion
from evalbench.runner import Corrida

_ICONO = {"mejora": "Mejora", "regresion": "Regresión", "sin_cambio": "Sin cambio significativo"}


def pct(x: float) -> str:
    return f"{x * 100:.1f} %"


def pp(x: float) -> str:
    return f"{x * 100:+.1f} pp"


def corrida_md(c: Corrida, fallidos: int = 10) -> str:
    lineas = [
        f"### {c.suite} · prompt `{c.prompt}` · `{c.modelo}`",
        "",
        "| Casos | Aprobados | Tasa | Puntaje medio | p50 | p95 | Tokens (entrada/salida) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| {c.total} | {c.aprobados} | {pct(c.tasa_aprobacion)} | {c.puntaje_medio:.3f} "
        f"| {c.latencia(50):.0f} ms | {c.latencia(95):.0f} ms "
        f"| {c.tokens_entrada:,} / {c.tokens_salida:,} |",
    ]
    malos = [r for r in c.resultados if not r.aprobado][:fallidos]
    if malos:
        lineas += ["", "| Caso | Motivo |", "| --- | --- |"]
        for r in malos:
            motivo = r.error or "; ".join(
                f"{m.nombre}: {m.detalle}" for m in r.metricas if not m.aprobado
            )
            lineas.append(f"| `{r.caso_id}` | {motivo.replace('|', '/')} |")
    return "\n".join(lineas) + "\n"


def comparacion_md(cmp: Comparacion) -> str:
    b, n = cmp.base, cmp.nueva
    lo, hi = cmp.intervalo_puntaje
    lineas = [
        f"## {_ICONO[cmp.veredicto]}: `{b.prompt}` → `{n.prompt}` en {b.suite}",
        "",
        "| | Base | Nueva | Diferencia |",
        "| --- | ---: | ---: | ---: |",
        f"| Tasa de aprobación | {pct(b.tasa_aprobacion)} | {pct(n.tasa_aprobacion)} "
        f"| {pp(cmp.diferencia_tasa)} |",
        f"| Puntaje medio | {b.puntaje_medio:.3f} | {n.puntaje_medio:.3f} "
        f"| {cmp.diferencia_puntaje:+.3f} (IC 95 %: {lo:+.3f} a {hi:+.3f}) |",
        f"| Latencia p50 | {b.latencia(50):.0f} ms | {n.latencia(50):.0f} ms | |",
        "",
        f"{cmp.casos_comunes} casos comparados: **{len(cmp.arreglos)} arreglados** y "
        f"**{len(cmp.regresiones)} con regresión**. McNemar exacto: p = {cmp.p_mcnemar:.3f} "
        f"(α = {cmp.alfa}). Se marca regresión si la tasa cae más de {cmp.max_caida * 100:.1f} pp "
        "o si cae de forma significativa.",
    ]
    if cmp.regresiones:
        lineas += ["", "**Regresiones:** " + ", ".join(f"`{c.caso_id}`" for c in cmp.regresiones)]
    if cmp.arreglos:
        lineas += ["", "**Arreglados:** " + ", ".join(f"`{c.caso_id}`" for c in cmp.arreglos)]
    if cmp.solo_en_base or cmp.solo_en_nueva:
        lineas += [
            "",
            f"Casos sin pareja: {len(cmp.solo_en_base)} solo en la base, "
            f"{len(cmp.solo_en_nueva)} solo en la nueva.",
        ]
    return "\n".join(lineas) + "\n"
