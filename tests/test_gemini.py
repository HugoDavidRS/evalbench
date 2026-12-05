from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import errors

from evalbench.providers.base import ErrorProveedor, ErrorReintentable, Solicitud
from evalbench.providers.gemini import ProveedorGemini, _espera_sugerida


class Modelos:
    def __init__(self, respuesta: Any = None, error: Exception | None = None) -> None:
        self.respuesta = respuesta
        self.error = error
        self.llamadas: list[dict[str, Any]] = []

    async def generate_content(self, **kwargs: Any) -> Any:
        self.llamadas.append(kwargs)
        if self.error:
            raise self.error
        return self.respuesta


def cliente(modelos: Modelos) -> Any:
    return SimpleNamespace(aio=SimpleNamespace(models=modelos))


async def test_convierte_la_respuesta_y_la_configuracion() -> None:
    uso = SimpleNamespace(prompt_token_count=31, candidates_token_count=12)
    modelos = Modelos(SimpleNamespace(text='{"a": 1}', usage_metadata=uso))
    p = ProveedorGemini("", cliente=cliente(modelos))
    g = await p.generar(Solicitud("gemini-x", "hola", sistema="sé breve", json=True, max_tokens=50))
    assert (g.texto, g.tokens_entrada, g.tokens_salida) == ('{"a": 1}', 31, 12)
    assert g.latencia_ms >= 0
    llamada = modelos.llamadas[0]
    assert (llamada["model"], llamada["contents"]) == ("gemini-x", "hola")
    config = llamada["config"]
    assert config.response_mime_type == "application/json"
    assert config.system_instruction == "sé breve"
    assert config.max_output_tokens == 50


async def test_respuesta_sin_texto_ni_uso() -> None:
    modelos = Modelos(SimpleNamespace(text=None, usage_metadata=None))
    g = await ProveedorGemini("", cliente=cliente(modelos)).generar(Solicitud("m", "x"))
    assert (g.texto, g.tokens_entrada) == ("", 0)
    assert modelos.llamadas[0]["config"].response_mime_type is None


def error_api(codigo: int, mensaje: str, estado: str) -> errors.APIError:
    datos = {"error": {"code": codigo, "message": mensaje, "status": estado}}
    tipo = errors.ClientError if codigo < 500 else errors.ServerError
    return tipo(codigo, datos)


async def test_429_es_reintentable_con_la_espera_sugerida() -> None:
    err = error_api(429, "Quota exceeded. Please retry in 21.5s.", "RESOURCE_EXHAUSTED")
    p = ProveedorGemini("", cliente=cliente(Modelos(error=err)))
    with pytest.raises(ErrorReintentable) as info:
        await p.generar(Solicitud("m", "x"))
    assert info.value.espera_sugerida == 21.5
    assert "429" in str(info.value)


async def test_503_es_reintentable_y_400_no() -> None:
    sobrecarga = ProveedorGemini(
        "", cliente=cliente(Modelos(error=error_api(503, "", "UNAVAILABLE")))
    )
    with pytest.raises(ErrorReintentable):
        await sobrecarga.generar(Solicitud("m", "x"))
    invalida = error_api(400, "API key not valid", "INVALID_ARGUMENT")
    p = ProveedorGemini("", cliente=cliente(Modelos(error=invalida)))
    with pytest.raises(ErrorProveedor) as info:
        await p.generar(Solicitud("m", "x"))
    assert not isinstance(info.value, ErrorReintentable)
    assert "API key not valid" in str(info.value)


async def test_error_de_red_es_reintentable() -> None:
    p = ProveedorGemini("", cliente=cliente(Modelos(error=TimeoutError("timeout"))))
    with pytest.raises(ErrorReintentable, match="error de red"):
        await p.generar(Solicitud("m", "x"))


def test_sin_clave_explica_donde_conseguirla() -> None:
    with pytest.raises(ErrorProveedor, match=r"aistudio\.google\.com"):
        ProveedorGemini("")


def test_con_clave_crea_el_cliente() -> None:
    assert ProveedorGemini("clave-de-prueba")._cliente is not None


def test_espera_sugerida() -> None:
    assert _espera_sugerida("{'retryDelay': '7s'}") == 7.0
    assert _espera_sugerida("sin pista") is None
