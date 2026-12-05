import json
from pathlib import Path

import pytest

from evalbench.almacen import (
    Almacen,
    ErrorAlmacen,
    a_json,
    desde_json,
    escribir_archivo,
    leer_archivo,
)
from evalbench.metricas import ResultadoMetrica
from evalbench.runner import Corrida, ResultadoCaso


def ejemplo(prompt: str = "v1", suite: str = "s") -> Corrida:
    return Corrida(
        suite,
        prompt,
        "modelo",
        [
            ResultadoCaso("a", '{"x": 1}', [ResultadoMetrica("m", 1.0, True)], 120.5, 10, 4),
            ResultadoCaso("b", "", [], error="cuota agotada"),
        ],
        etiqueta="abc123",
    )


def test_guardar_obtener_listar_y_borrar(tmp_path: Path) -> None:
    db = Almacen(tmp_path / "sub" / "h.db")
    id1 = db.guardar(ejemplo("v1"))
    id2 = db.guardar(ejemplo("v2"))
    db.guardar(ejemplo("v1", suite="otra"))
    c = db.obtener(id1)
    assert c.id == id1
    assert (c.prompt, c.etiqueta, c.resultados[0].latencia_ms) == ("v1", "abc123", 120.5)
    assert c.resultados[0].metricas[0] == ResultadoMetrica("m", 1.0, True, "")
    assert c.resultados[1].error == "cuota agotada"
    assert [x.id for x in db.listar("s")] == [id2, id1]
    assert len(db.listar()) == 3
    assert db.suites() == ["otra", "s"]
    db.borrar(id1)
    with pytest.raises(ErrorAlmacen, match="no existe"):
        db.obtener(id1)
    with pytest.raises(ErrorAlmacen):
        db.borrar(id1)
    db.cerrar()


def test_json_ida_y_vuelta(tmp_path: Path) -> None:
    original = ejemplo()
    datos = a_json(original)
    assert datos["resumen"]["tasa_aprobacion"] == 0.5
    copia = desde_json(json.loads(json.dumps(datos)))
    assert copia.resultados == original.resultados
    ruta = tmp_path / "x" / "corrida.json"
    escribir_archivo(original, ruta)
    assert leer_archivo(ruta).etiqueta == "abc123"


@pytest.mark.parametrize(
    "datos",
    [{"formato": 99}, {"formato": 1, "suite": "s"}],
)
def test_json_invalido(datos: dict[str, object]) -> None:
    with pytest.raises(ErrorAlmacen):
        desde_json(datos)


def test_archivo_ilegible(tmp_path: Path) -> None:
    (tmp_path / "malo.json").write_text("{", encoding="utf-8")
    with pytest.raises(ErrorAlmacen, match="no se pudo leer"):
        leer_archivo(tmp_path / "malo.json")
