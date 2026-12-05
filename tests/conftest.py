from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from evalbench.providers.base import ErrorProveedor, Generacion, Solicitud
from evalbench.suite import Suite, cargar_suite

RAIZ = Path(__file__).resolve().parents[1]


class Guionado:
    """Proveedor de prueba: responde con una función de la solicitud."""

    def __init__(self, responder: Callable[[Solicitud], str]) -> None:
        self.responder = responder
        self.solicitudes: list[Solicitud] = []

    async def generar(self, solicitud: Solicitud) -> Generacion:
        self.solicitudes.append(solicitud)
        texto = self.responder(solicitud)
        return Generacion(texto, tokens_entrada=10, tokens_salida=5, latencia_ms=100.0)


class SiempreFalla:
    async def generar(self, solicitud: Solicitud) -> Generacion:
        raise ErrorProveedor("clave inválida")


SUITE_MINI = """
nombre: mini
modelo: modelo-prueba
salida: json
prompts:
  v1: "Clasifica: {{texto}}"
  v2: "Clasifica con cuidado: {{texto}}"
metricas:
  - tipo: json_valido
  - tipo: campo_igual
    campo: color
casos:
  - id: a
    entradas: {texto: "el cielo"}
    esperado: {color: azul}
  - id: b
    entradas: {texto: "el pasto"}
    esperado: {color: verde}
  - id: c
    entradas: {texto: "la sangre"}
    esperado: {color: rojo}
"""

COLORES = {"el cielo": "azul", "el pasto": "verde", "la sangre": "rojo"}


def responder_bien(s: Solicitud) -> str:
    texto = s.prompt.split(": ", 1)[1]
    return json.dumps({"color": COLORES[texto]})


@pytest.fixture
def ruta_mini(tmp_path: Path) -> Path:
    ruta = tmp_path / "mini.yaml"
    ruta.write_text(SUITE_MINI, encoding="utf-8")
    return ruta


@pytest.fixture
def mini(ruta_mini: Path) -> Suite:
    return cargar_suite(ruta_mini)
