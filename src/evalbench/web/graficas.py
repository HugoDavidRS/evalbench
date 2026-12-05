"""Gráfica de tendencia en SVG generada en el servidor (sin JavaScript)."""

from __future__ import annotations

from html import escape

from evalbench.runner import Corrida

ANCHO, ALTO = 760, 240
IZQ, DER, ARR, ABA = 44, 16, 16, 30


def tendencia_svg(corridas: list[Corrida], colores: dict[str, str]) -> str:
    """Tasa de aprobación de cada corrida, una serie por versión de prompt."""
    n = len(corridas)
    ancho_util = ANCHO - IZQ - DER
    alto_util = ALTO - ARR - ABA

    def x(i: int) -> float:
        return IZQ + (ancho_util * i / (n - 1) if n > 1 else ancho_util / 2)

    def y(v: float) -> float:
        return ARR + alto_util * (1 - v)

    partes = [
        f'<svg viewBox="0 0 {ANCHO} {ALTO}" role="img" class="grafica" '
        'aria-label="Tasa de aprobación por corrida">'
    ]
    for v in (0, 0.25, 0.5, 0.75, 1):
        partes.append(
            f'<line x1="{IZQ}" x2="{ANCHO - DER}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="rejilla"/>'
            f'<text x="{IZQ - 8}" y="{y(v) + 4:.1f}" class="eje" text-anchor="end">{v:.0%}</text>'
        )
    for prompt, color in colores.items():
        puntos = [(i, c) for i, c in enumerate(corridas) if c.prompt == prompt]
        if len(puntos) > 1:
            trazo = " ".join(f"{x(i):.1f},{y(c.tasa_aprobacion):.1f}" for i, c in puntos)
            partes.append(
                f'<polyline points="{trazo}" fill="none" stroke="{color}" stroke-width="2" '
                'stroke-linejoin="round"/>'
            )
        for i, c in puntos:
            titulo = escape(
                f"#{c.id} · prompt {c.prompt} · {c.tasa_aprobacion:.1%} · {c.creada[:16]}"
            )
            cx, cy = f"{x(i):.1f}", f"{y(c.tasa_aprobacion):.1f}"
            partes.append(
                f'<a href="/corridas/{c.id}">'
                f'<circle cx="{cx}" cy="{cy}" r="5" fill="{color}" class="punto">'
                f"<title>{titulo}</title></circle>"
                f'<circle cx="{cx}" cy="{cy}" r="12" fill="transparent">'
                f"<title>{titulo}</title></circle></a>"
            )
    for i, c in enumerate(corridas):
        if n <= 12 or i % max(1, n // 10) == 0:
            partes.append(
                f'<text x="{x(i):.1f}" y="{ALTO - 8}" class="eje" '
                f'text-anchor="middle">#{c.id}</text>'
            )
    partes.append("</svg>")
    return "".join(partes)
