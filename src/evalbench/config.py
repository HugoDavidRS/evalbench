"""Configuración: variables de entorno y archivo .env."""

from __future__ import annotations

import os
from pathlib import Path


def leer_env(ruta: str | Path = ".env") -> dict[str, str]:
    """Lee un .env sencillo (CLAVE=valor, comentarios con #). No pisa el entorno."""
    valores: dict[str, str] = {}
    archivo = Path(ruta)
    if not archivo.is_file():
        return valores
    for cruda in archivo.read_text(encoding="utf-8").splitlines():
        linea = cruda.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, _, valor = linea.partition("=")
        clave = clave.removeprefix("export ").strip()
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "'\"":
            valor = valor[1:-1]
        valores[clave] = valor
    return valores


def clave_gemini(ruta_env: str | Path = ".env") -> str:
    return os.environ.get("GEMINI_API_KEY") or leer_env(ruta_env).get("GEMINI_API_KEY", "")


def ruta_db() -> Path:
    return Path(os.environ.get("EVALBENCH_DB", ".evalbench/historial.db"))
