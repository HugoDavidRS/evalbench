"""Panel web con FastAPI: historial, detalle de corridas y comparación."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from evalbench import __version__
from evalbench.almacen import Almacen, ErrorAlmacen, a_json
from evalbench.comparar import comparar
from evalbench.metricas import leer_json
from evalbench.reporte import pct, pp
from evalbench.runner import Corrida
from evalbench.web.graficas import tendencia_svg

AQUI = Path(__file__).parent
PALETA = ["#2a6fdb", "#e0782b", "#1f9d74", "#a24fd0", "#c43d5c", "#7a8a14"]


def _bonito(texto: str) -> str:
    """Si la salida es JSON la muestra indentada; si no, tal cual."""
    try:
        return json.dumps(leer_json(texto), ensure_ascii=False, indent=2)
    except (json.JSONDecodeError, TypeError):
        return texto


def crear_app(ruta_db: str | Path) -> FastAPI:
    almacen = Almacen(ruta_db)

    @asynccontextmanager
    async def ciclo(_app: FastAPI) -> AsyncIterator[None]:
        yield
        almacen.cerrar()

    app = FastAPI(
        title="evalbench",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        lifespan=ciclo,
    )
    app.mount("/static", StaticFiles(directory=AQUI / "static"), name="static")
    plantillas = Jinja2Templates(directory=AQUI / "templates")
    plantillas.env.filters.update(pct=pct, pp=pp, bonito=_bonito)
    plantillas.env.globals["version"] = __version__
    app.state.almacen = almacen

    def obtener(corrida_id: int) -> Corrida:
        try:
            return almacen.obtener(corrida_id)
        except ErrorAlmacen as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/", response_class=HTMLResponse)
    def inicio(request: Request, suite: str | None = None) -> HTMLResponse:
        suites = almacen.suites()
        reciente = almacen.listar(limite=1)
        actual = suite if suite in suites else (reciente[0].suite if reciente else None)
        lista = almacen.listar(actual, 200) if actual else []
        prompts = sorted({c.prompt for c in lista})
        colores = {p: PALETA[i % len(PALETA)] for i, p in enumerate(prompts)}
        ultimas: dict[str, Corrida] = {}
        for c in lista:
            ultimas.setdefault(c.prompt, c)
        grafica = tendencia_svg(list(reversed(lista)), colores) if lista else ""
        return plantillas.TemplateResponse(
            request,
            "inicio.html",
            {
                "suites": suites,
                "suite": actual,
                "corridas": lista,
                "ultimas": [ultimas[p] for p in prompts],
                "colores": colores,
                "grafica": grafica,
            },
        )

    @app.get("/corridas/{corrida_id}", response_class=HTMLResponse)
    def detalle(
        request: Request, corrida_id: int, filtro: str = Query("reprobados")
    ) -> HTMLResponse:
        c = obtener(corrida_id)
        casos = [r for r in c.resultados if filtro == "todos" or not r.aprobado]
        return plantillas.TemplateResponse(
            request,
            "corrida.html",
            {"c": c, "casos": casos, "filtro": filtro, "metricas": sorted(c.por_metrica().items())},
        )

    @app.get("/comparar", response_class=HTMLResponse)
    def comparar_pagina(
        request: Request, base: int, nueva: int, max_caida: float = 0.02
    ) -> HTMLResponse:
        try:
            cmp = comparar(obtener(base), obtener(nueva), max_caida=max_caida)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        salidas_b = {r.caso_id: r for r in cmp.base.resultados}
        salidas_n = {r.caso_id: r for r in cmp.nueva.resultados}
        return plantillas.TemplateResponse(
            request,
            "comparar.html",
            {"cmp": cmp, "rb": salidas_b, "rn": salidas_n},
        )

    @app.get("/api/corridas")
    def api_corridas(suite: str | None = None, limite: int = 50) -> list[dict[str, Any]]:
        return [
            {"id": c.id, **{k: v for k, v in a_json(c).items() if k != "resultados"}}
            for c in almacen.listar(suite, limite)
        ]

    @app.get("/api/corridas/{corrida_id}")
    def api_corrida(corrida_id: int) -> dict[str, Any]:
        return {"id": corrida_id, **a_json(obtener(corrida_id))}

    @app.get("/api/comparar")
    def api_comparar(base: int, nueva: int, max_caida: float = 0.02) -> dict[str, Any]:
        try:
            cmp = comparar(obtener(base), obtener(nueva), max_caida=max_caida)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {
            "veredicto": cmp.veredicto,
            "casos_comunes": cmp.casos_comunes,
            "diferencia_tasa": cmp.diferencia_tasa,
            "diferencia_puntaje": cmp.diferencia_puntaje,
            "intervalo_puntaje": list(cmp.intervalo_puntaje),
            "p_mcnemar": cmp.p_mcnemar,
            "regresiones": [asdict(x) for x in cmp.regresiones],
            "arreglos": [asdict(x) for x in cmp.arreglos],
        }

    return app
