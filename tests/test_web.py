from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from evalbench.almacen import Almacen
from evalbench.metricas import ResultadoMetrica
from evalbench.runner import Corrida, ResultadoCaso
from evalbench.web.app import crear_app


def corrida(prompt: str, aprobados: list[bool], suite: str = "tickets") -> Corrida:
    res = [
        ResultadoCaso(
            f"caso-{i}",
            '{"categoria": "envio"}' if ok else "texto <b>libre</b>",
            [
                ResultadoMetrica(
                    "campo_igual:categoria", float(ok), ok, "" if ok else "'x' en vez de 'y'"
                )
            ],
            100.0 + i,
            20,
            8,
        )
        for i, ok in enumerate(aprobados)
    ]
    return Corrida(suite, prompt, "gemini-prueba", res, etiqueta="abc123")


@pytest.fixture
def cliente(tmp_path: Path) -> Iterator[TestClient]:
    db = tmp_path / "h.db"
    with Almacen(db) as almacen:
        almacen.guardar(corrida("v1", [False] * 6 + [True] * 6))
        almacen.guardar(corrida("v2", [True] * 12))
        almacen.guardar(corrida("v1", [True], suite="otra"))
        almacen.guardar(corrida("v2", [True] * 12))  # la más reciente decide la suite inicial
    with TestClient(crear_app(db)) as c:
        yield c


def test_inicio_vacio(tmp_path: Path) -> None:
    with TestClient(crear_app(tmp_path / "vacia.db")) as c:
        r = c.get("/")
    assert r.status_code == 200
    assert "Todavía no hay corridas" in r.text


def test_inicio_con_historial(cliente: TestClient) -> None:
    r = cliente.get("/")
    assert r.status_code == 200
    assert "<svg" in r.text
    assert "prompt v2" in r.text
    assert "100.0 %" in r.text
    assert 'value="otra"' in r.text  # selector de suites
    otra = cliente.get("/?suite=otra")
    assert "<h1>otra</h1>" in otra.text


def test_detalle_de_corrida(cliente: TestClient) -> None:
    r = cliente.get("/corridas/1")
    assert r.status_code == 200
    assert "Reprobados (6)" in r.text
    assert "caso-0" in r.text
    assert "caso-11" not in r.text
    assert "&lt;b&gt;libre&lt;/b&gt;" in r.text  # la salida del modelo se escapa
    todos = cliente.get("/corridas/1?filtro=todos")
    assert "caso-11" in todos.text
    assert "&#34;categoria&#34;: &#34;envio&#34;" in todos.text or "categoria" in todos.text
    assert cliente.get("/corridas/2").text.count("Ningún caso reprobado") == 1
    assert cliente.get("/corridas/99").status_code == 404


def test_comparacion(cliente: TestClient) -> None:
    r = cliente.get("/comparar?base=1&nueva=2")
    assert r.status_code == 200
    assert "Mejora significativa" in r.text
    assert "Arreglados (6)" in r.text
    assert cliente.get("/comparar?base=1&nueva=3").status_code == 400
    assert "Regresión" in cliente.get("/comparar?base=2&nueva=1").text


def test_api(cliente: TestClient) -> None:
    lista = cliente.get("/api/corridas?suite=tickets").json()
    assert [c["id"] for c in lista] == [4, 2, 1]
    assert "resultados" not in lista[0]
    detalle = cliente.get("/api/corridas/1").json()
    assert detalle["resumen"]["aprobados"] == 6
    assert len(detalle["resultados"]) == 12
    cmp = cliente.get("/api/comparar?base=1&nueva=2").json()
    assert cmp["veredicto"] == "mejora"
    assert len(cmp["arreglos"]) == 6
    assert cliente.get("/api/comparar?base=1&nueva=3").status_code == 400
    assert cliente.get("/api/docs").status_code == 200
    assert cliente.get("/static/estilo.css").status_code == 200
