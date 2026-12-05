"""Comparación pareada de dos corridas de la misma suite.

Las dos corridas evalúan los mismos casos, así que la comparación es pareada:
- Para aprobado/reprobado se usa la prueba exacta de McNemar, que solo mira
  los casos que cambiaron (los que pasaron a reprobar y los que se arreglaron).
- Para el puntaje medio se calcula un intervalo de confianza del 95 % de la
  diferencia con bootstrap pareado.
"""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass
from math import comb
from typing import Literal

from evalbench.runner import Corrida

Veredicto = Literal["mejora", "regresion", "sin_cambio"]


@dataclass(frozen=True)
class Cambio:
    caso_id: str
    antes: bool
    despues: bool
    puntaje_antes: float
    puntaje_despues: float


@dataclass(frozen=True)
class Comparacion:
    base: Corrida
    nueva: Corrida
    casos_comunes: int
    regresiones: list[Cambio]
    arreglos: list[Cambio]
    solo_en_base: list[str]
    solo_en_nueva: list[str]
    diferencia_tasa: float
    diferencia_puntaje: float
    intervalo_puntaje: tuple[float, float]
    p_mcnemar: float
    veredicto: Veredicto
    max_caida: float
    alfa: float


def mcnemar_exacto(b: int, c: int) -> float:
    """Valor p bilateral de McNemar exacto con b y c casos discordantes."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    cola = sum(comb(n, i) for i in range(k + 1)) / (1 << n)
    return min(1.0, 2 * cola)


def bootstrap_pareado(
    diferencias: list[float], repeticiones: int = 10_000, semilla: int = 7
) -> tuple[float, float]:
    """Intervalo del 95 % para la media de las diferencias por caso."""
    if not diferencias:
        return (0.0, 0.0)
    rng = random.Random(semilla)
    n = len(diferencias)
    medias = sorted(statistics.fmean(rng.choices(diferencias, k=n)) for _ in range(repeticiones))
    return (medias[int(0.025 * repeticiones)], medias[int(0.975 * repeticiones) - 1])


def comparar(
    base: Corrida, nueva: Corrida, *, max_caida: float = 0.02, alfa: float = 0.05
) -> Comparacion:
    if base.suite != nueva.suite:
        raise ValueError(f"las corridas son de suites distintas: {base.suite} y {nueva.suite}")
    antes = {r.caso_id: r for r in base.resultados}
    despues = {r.caso_id: r for r in nueva.resultados}
    comunes = [cid for cid in antes if cid in despues]

    regresiones: list[Cambio] = []
    arreglos: list[Cambio] = []
    diferencias: list[float] = []
    for cid in comunes:
        a, d = antes[cid], despues[cid]
        diferencias.append(d.puntaje - a.puntaje)
        cambio = Cambio(cid, a.aprobado, d.aprobado, a.puntaje, d.puntaje)
        if a.aprobado and not d.aprobado:
            regresiones.append(cambio)
        elif d.aprobado and not a.aprobado:
            arreglos.append(cambio)

    n = len(comunes) or 1
    tasa_antes = sum(antes[c].aprobado for c in comunes) / n
    tasa_despues = sum(despues[c].aprobado for c in comunes) / n
    dif_tasa = tasa_despues - tasa_antes
    dif_puntaje = statistics.fmean(diferencias) if diferencias else 0.0
    p = mcnemar_exacto(len(regresiones), len(arreglos))
    intervalo = bootstrap_pareado(diferencias)

    veredicto: Veredicto = "sin_cambio"
    if dif_tasa < -max_caida or (p < alfa and dif_tasa < 0):
        veredicto = "regresion"
    elif p < alfa and dif_tasa > 0:
        veredicto = "mejora"

    return Comparacion(
        base=base,
        nueva=nueva,
        casos_comunes=len(comunes),
        regresiones=regresiones,
        arreglos=arreglos,
        solo_en_base=[c for c in antes if c not in despues],
        solo_en_nueva=[c for c in despues if c not in antes],
        diferencia_tasa=dif_tasa,
        diferencia_puntaje=dif_puntaje,
        intervalo_puntaje=intervalo,
        p_mcnemar=p,
        veredicto=veredicto,
        max_caida=max_caida,
        alfa=alfa,
    )
