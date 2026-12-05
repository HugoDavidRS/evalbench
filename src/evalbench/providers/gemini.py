"""Proveedor para la API de Gemini (google-genai)."""

from __future__ import annotations

import re
import time
from typing import Any

from evalbench.providers.base import ErrorProveedor, ErrorReintentable, Generacion, Solicitud

_REINTENTABLES = {408, 429, 500, 502, 503, 504}
_ESPERA = re.compile(r"retry in ([0-9.]+)s|'retryDelay': '([0-9.]+)s'", re.IGNORECASE)


class ProveedorGemini:
    def __init__(self, clave: str, cliente: Any = None) -> None:
        if cliente is None:
            if not clave:
                raise ErrorProveedor(
                    "falta GEMINI_API_KEY: créala en https://aistudio.google.com/apikey "
                    "y guárdala en el archivo .env"
                )
            from google import genai

            cliente = genai.Client(api_key=clave)
        self._cliente = cliente

    async def generar(self, solicitud: Solicitud) -> Generacion:
        from google.genai import errors, types

        config = types.GenerateContentConfig(
            temperature=solicitud.temperatura,
            max_output_tokens=solicitud.max_tokens,
            system_instruction=solicitud.sistema or None,
            response_mime_type="application/json" if solicitud.json else None,
        )
        inicio = time.perf_counter()
        try:
            respuesta = await self._cliente.aio.models.generate_content(
                model=solicitud.modelo, contents=solicitud.prompt, config=config
            )
        except errors.APIError as exc:
            mensaje = f"Gemini respondió {exc.code}: {exc.message or exc.status or ''}".strip()
            if exc.code in _REINTENTABLES:
                raise ErrorReintentable(mensaje, _espera_sugerida(str(exc))) from exc
            raise ErrorProveedor(mensaje) from exc
        except (OSError, TimeoutError) as exc:
            raise ErrorReintentable(f"error de red: {exc}") from exc
        latencia = (time.perf_counter() - inicio) * 1000

        uso = respuesta.usage_metadata
        return Generacion(
            texto=respuesta.text or "",
            tokens_entrada=(uso.prompt_token_count or 0) if uso else 0,
            tokens_salida=(uso.candidates_token_count or 0) if uso else 0,
            latencia_ms=latencia,
        )


def _espera_sugerida(texto: str) -> float | None:
    m = _ESPERA.search(texto)
    if not m:
        return None
    return float(m.group(1) or m.group(2))
