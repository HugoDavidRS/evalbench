import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from evalbench import cli
from evalbench.providers import gemini
from tests.conftest import Guionado, responder_bien

runner = CliRunner()


@pytest.fixture
def entorno(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Gemini falso, sin .env real y una base de datos temporal."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("EVALBENCH_DB", str(tmp_path / "h.db"))
    monkeypatch.setenv("GEMINI_API_KEY", "clave-falsa")

    class GeminiFalso(Guionado):
        def __init__(self, clave: str) -> None:
            assert clave == "clave-falsa"
            super().__init__(responder_bien)

    monkeypatch.setattr(gemini, "ProveedorGemini", GeminiFalso)
    return tmp_path


def invocar(*args: str) -> tuple[int, str]:
    r = runner.invoke(cli.app, list(args))
    return r.exit_code, r.output


def test_version() -> None:
    codigo, salida = invocar("--version")
    assert codigo == 0
    assert salida.startswith("evalbench ")


def test_run_graba_casete_y_luego_reproduce(entorno: Path, ruta_mini: Path) -> None:
    casete = entorno / "casete.jsonl"
    codigo, salida = invocar(
        "run", str(ruta_mini), "-p", "v1", "--casete", str(casete), "--rpm", "0"
    )
    assert codigo == 0, salida
    assert "100.0 %" in salida
    assert "casete: 0 reproducidas, 3 nuevas" in salida
    codigo, salida = invocar(
        "run",
        str(ruta_mini),
        "-p",
        "v1",
        "--casete",
        str(casete),
        "--modo",
        "reproducir",
        "--exportar",
        "corrida.json",
        "--minimo",
        "0.9",
    )
    assert codigo == 0, salida
    assert "casete: 3 reproducidas, 0 nuevas" in salida
    assert json.loads((entorno / "corrida.json").read_text())["resumen"]["aprobados"] == 3


def test_run_sin_casete_reprobando_y_con_minimo(
    entorno: Path, ruta_mini: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Malo(Guionado):
        def __init__(self, clave: str) -> None:
            super().__init__(lambda s: '{"color": "gris"}')

    monkeypatch.setattr(gemini, "ProveedorGemini", Malo)
    codigo, salida = invocar("run", str(ruta_mini), "-p", "v1", "--rpm", "0", "--minimo", "0.5")
    assert codigo == 1
    assert "Casos reprobados (3)" in salida
    assert "'gris' en vez de 'azul'" in salida


def test_run_errores_de_uso(entorno: Path, ruta_mini: Path) -> None:
    codigo, salida = invocar("run", str(ruta_mini), "-p", "v7")
    assert codigo == 2
    assert "no tiene el prompt 'v7'" in salida
    codigo, salida = invocar("run", str(ruta_mini), "-p", "v1", "--solo", "zzz")
    assert codigo == 2
    assert "ningún caso coincide" in salida
    codigo, salida = invocar(
        "run", str(ruta_mini), "-p", "v1", "--casete", "nada.jsonl", "--modo", "reproducir"
    )
    assert codigo == 1
    assert "todos los casos fallaron" in salida


def test_corridas_ver_comparar_exportar_importar(entorno: Path, ruta_mini: Path) -> None:
    codigo, salida = invocar("corridas")
    assert "Todavía no hay corridas" in salida
    assert invocar("run", str(ruta_mini), "-p", "v1", "--rpm", "0", "--solo", "a")[0] == 0
    assert invocar("run", str(ruta_mini), "-p", "v2", "--rpm", "0", "--etiqueta", "abc")[0] == 0
    codigo, salida = invocar("corridas", "--suite", "mini")
    assert codigo == 0
    assert "abc" in salida
    codigo, salida = invocar("ver", "2")
    assert codigo == 0
    assert "Corrida #2" in salida
    codigo, salida = invocar("ver", "99")
    assert codigo == 2
    assert "no existe la corrida 99" in salida

    codigo, salida = invocar("comparar", "1", "2")
    assert codigo == 0, salida
    assert "SIN CAMBIO" in salida
    codigo, salida = invocar("exportar", "1", "base.json")
    assert codigo == 0
    codigo, salida = invocar("comparar", "base.json", "2", "--formato", "md", "--salida", "r.md")
    assert codigo == 0
    assert salida.startswith("## Sin cambio significativo")
    assert (entorno / "r.md").read_text(encoding="utf-8") == salida
    codigo, salida = invocar("importar", "base.json")
    assert (codigo, salida.strip()) == (0, "importada como corrida #3")
    assert invocar("exportar", "99", "x.json")[0] == 2
    assert invocar("importar", "x.json")[0] == 2
    assert invocar("comparar", "1", "99")[0] == 2


def test_comparar_con_regresion_sale_con_1(
    entorno: Path, ruta_mini: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert invocar("run", str(ruta_mini), "-p", "v1", "--rpm", "0")[0] == 0

    class Peor(Guionado):
        def __init__(self, clave: str) -> None:
            super().__init__(lambda s: '{"color": "azul"}')

    monkeypatch.setattr(gemini, "ProveedorGemini", Peor)
    assert invocar("run", str(ruta_mini), "-p", "v2", "--rpm", "0")[0] == 0
    codigo, salida = invocar("comparar", "1", "2")
    assert codigo == 1
    assert "REGRESIÓN" in salida
    assert "regresiones: b, c" in salida
    codigo, salida = invocar("comparar", "2", "1")
    assert codigo == 0
    assert "arreglados: b, c" in salida


def test_validar(entorno: Path, ruta_mini: Path) -> None:
    malo = entorno / "malo.yaml"
    malo.write_text("nombre: x\n", encoding="utf-8")
    codigo, salida = invocar("validar", str(ruta_mini), str(malo))
    assert codigo == 1
    # Rich ajusta las líneas al ancho de la consola y la ruta temporal de Linux es larga.
    salida = " ".join(salida.split())
    assert "mini.yaml: 3 casos, prompts v1, v2" in salida
    assert "no es una suite válida" in salida


def test_servir_arranca_uvicorn(entorno: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    llamado: dict[str, object] = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: llamado.update(kw))
    codigo, salida = invocar("servir", "--puerto", "8123")
    assert codigo == 0
    assert llamado["port"] == 8123
    assert "http://127.0.0.1:8123" in salida
