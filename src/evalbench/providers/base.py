"""Contrato común de los proveedores."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Protocol


class ErrorProveedor(Exception):
    """Falla definitiva del proveedor (clave inválida, solicitud rechazada...)."""


class ErrorReintentable(ErrorProveedor):
    """Falla pasajera: límite de cuota, sobrecarga o error de red."""

    def __init__(self, mensaje: str, espera_sugerida: float | None = None) -> None:
        super().__init__(mensaje)
        self.espera_sugerida = espera_sugerida


@dataclass(frozen=True)
class Solicitud:
    modelo: str
    prompt: str
    sistema: str = ""
    temperatura: float = 0.0
    max_tokens: int = 1024
    json: bool = False

    def huella(self) -> str:
        """Identifica la solicitud de forma estable para el casete de respuestas."""
        datos = json.dumps(asdict(self), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(datos.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Generacion:
    texto: str
    tokens_entrada: int = 0
    tokens_salida: int = 0
    latencia_ms: float = 0.0
    desde_casete: bool = False


class Proveedor(Protocol):
    async def generar(self, solicitud: Solicitud) -> Generacion: ...
