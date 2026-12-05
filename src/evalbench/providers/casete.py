"""Casete de respuestas: graba lo que responde el modelo y lo reproduce después.

Sirve para dos cosas: no volver a pagar (ni gastar cuota) por solicitudes ya
hechas, y correr la evaluación en CI sin clave de API y con resultados
deterministas.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Literal

from evalbench.providers.base import ErrorProveedor, Generacion, Proveedor, Solicitud

Modo = Literal["grabar", "reproducir"]


class CaseteIncompleto(ErrorProveedor):
    """El casete no tiene la respuesta y el modo no permite llamar al modelo."""


class ProveedorConCasete:
    def __init__(self, ruta: str | Path, modo: Modo, interno: Proveedor | None = None) -> None:
        if modo == "grabar" and interno is None:
            raise ValueError("el modo grabar necesita un proveedor real")
        self._ruta = Path(ruta)
        self._modo = modo
        self._interno = interno
        self._entradas: dict[str, dict[str, object]] = {}
        self._candado = asyncio.Lock()
        if self._ruta.exists():
            for numero, linea in enumerate(self._ruta.read_text(encoding="utf-8").splitlines(), 1):
                if not linea.strip():
                    continue
                try:
                    entrada = json.loads(linea)
                    self._entradas[entrada["huella"]] = entrada
                except (json.JSONDecodeError, KeyError) as exc:
                    raise ErrorProveedor(f"{self._ruta}:{numero}: línea de casete dañada") from exc
        self.aciertos = 0
        self.nuevas = 0

    async def generar(self, solicitud: Solicitud) -> Generacion:
        huella = solicitud.huella()
        guardada = self._entradas.get(huella)
        if guardada is not None:
            self.aciertos += 1
            return Generacion(
                texto=str(guardada["texto"]),
                tokens_entrada=int(str(guardada.get("tokens_entrada", 0))),
                tokens_salida=int(str(guardada.get("tokens_salida", 0))),
                latencia_ms=float(str(guardada.get("latencia_ms", 0.0))),
                desde_casete=True,
            )
        if self._modo == "reproducir" or self._interno is None:
            raise CaseteIncompleto(
                f"el casete {self._ruta.name} no tiene esta solicitud; "
                "vuelve a grabarlo con --modo grabar y una clave de API"
            )
        generacion = await self._interno.generar(solicitud)
        entrada: dict[str, object] = {
            "huella": huella,
            "modelo": solicitud.modelo,
            "texto": generacion.texto,
            "tokens_entrada": generacion.tokens_entrada,
            "tokens_salida": generacion.tokens_salida,
            "latencia_ms": round(generacion.latencia_ms, 1),
        }
        async with self._candado:
            self._entradas[huella] = entrada
            self._ruta.parent.mkdir(parents=True, exist_ok=True)
            with self._ruta.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
            self.nuevas += 1
        return generacion
