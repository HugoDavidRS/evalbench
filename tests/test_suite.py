from pathlib import Path

import pytest

from evalbench.suite import CampoIgual, SuiteError, cargar_suite
from tests.conftest import RAIZ


def test_carga_las_suites_del_repositorio() -> None:
    tickets = cargar_suite(RAIZ / "suites" / "tickets-soporte.yaml")
    assert len(tickets.casos) == 40
    assert "{{ticket}}" in tickets.prompts["v2"]  # leído desde prompts/tickets_v2.txt
    politicas = cargar_suite(RAIZ / "suites" / "respuestas-politicas.yaml")
    assert politicas.sistema.startswith("Eres el asistente")


def test_render_sustituye_variables(mini) -> None:  # type: ignore[no-untyped-def]
    assert mini.render("v1", mini.casos[0]) == "Clasifica: el cielo"


def test_prompt_inexistente(mini) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(SuiteError, match="hay: v1, v2"):
        mini.render("v9", mini.casos[0])


def test_metricas_por_caso_reemplazan_las_de_la_suite(tmp_path: Path) -> None:
    ruta = tmp_path / "s.yaml"
    ruta.write_text(
        """
nombre: s
prompts: {v1: "{{x}}"}
metricas: [{tipo: json_valido}]
casos:
  - {id: a, entradas: {x: "1"}}
  - id: b
    entradas: {x: "2"}
    metricas: [{tipo: campo_igual, campo: n}]
""",
        encoding="utf-8",
    )
    s = cargar_suite(ruta)
    assert [m.tipo for m in s.metricas_de(s.casos[0])] == ["json_valido"]
    assert isinstance(s.metricas_de(s.casos[1])[0], CampoIgual)


@pytest.mark.parametrize(
    ("contenido", "mensaje"),
    [
        ("nombre: s\n: : :", "no es YAML válido"),
        ("- una\n- lista", "se esperaba un mapa"),
        (
            "nombre: s\nprompts: {v1: '{{x}}'}\nmetricas: [{tipo: json_valido}]\n"
            "casos: [{id: a, entradas: {x: '1'}}, {id: a, entradas: {x: '2'}}]",
            "ids de caso repetidos: a",
        ),
        (
            "nombre: s\nprompts: {v1: '{{x}} {{y}}'}\nmetricas: [{tipo: json_valido}]\n"
            "casos: [{id: a, entradas: {x: '1'}}]",
            "usa \\['y'\\]",
        ),
        (
            "nombre: s\nprompts: {v1: 'hola'}\nmetricas: [{tipo: inventada}]\n"
            "casos: [{id: a, entradas: {}}]",
            "metricas.0",
        ),
        (
            "nombre: s\nprompts: {v1: 'hola'}\nmetricas: [{tipo: regex, patron: '('}]\n"
            "casos: [{id: a, entradas: {}}]",
            "regex inválida",
        ),
        (
            "nombre: Con Espacios\nprompts: {v1: 'hola'}\nmetricas: [{tipo: json_valido}]\n"
            "casos: [{id: a, entradas: {}}]",
            "nombre",
        ),
        ("nombre: s\nprompts: {v1: falta.txt}\n", "no se pudo leer el prompt"),
    ],
)
def test_errores_claros(tmp_path: Path, contenido: str, mensaje: str) -> None:
    ruta = tmp_path / "s.yaml"
    ruta.write_text(contenido, encoding="utf-8")
    with pytest.raises(SuiteError, match=mensaje):
        cargar_suite(ruta)


def test_archivo_inexistente(tmp_path: Path) -> None:
    with pytest.raises(SuiteError, match="no se pudo leer"):
        cargar_suite(tmp_path / "nada.yaml")
