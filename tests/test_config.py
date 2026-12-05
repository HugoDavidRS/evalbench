from pathlib import Path

import pytest

from evalbench.config import clave_gemini, leer_env, ruta_db


def test_leer_env(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "# comentario\nGEMINI_API_KEY='abc'\nexport OTRA = \"x y\"\nSIN_IGUAL\n\n",
        encoding="utf-8",
    )
    assert leer_env(env) == {"GEMINI_API_KEY": "abc", "OTRA": "x y"}
    assert leer_env(tmp_path / "no-existe") == {}


def test_el_entorno_gana_al_archivo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=del-archivo\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert clave_gemini(env) == "del-archivo"
    monkeypatch.setenv("GEMINI_API_KEY", "del-entorno")
    assert clave_gemini(env) == "del-entorno"


def test_ruta_db(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EVALBENCH_DB", raising=False)
    assert ruta_db() == Path(".evalbench/historial.db")
    monkeypatch.setenv("EVALBENCH_DB", "otra.db")
    assert ruta_db() == Path("otra.db")
