"""Métricas: cada una devuelve un puntaje entre 0 y 1 y si el caso la aprueba."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from evalbench.providers.base import ErrorProveedor, Proveedor, Solicitud
from evalbench.suite import (
    CampoIgual,
    Caso,
    Contiene,
    Exacto,
    JsonValido,
    Juez,
    LongitudMaxima,
    Metrica,
    NoContiene,
    NumeroCercano,
    Regex,
)

_BLOQUE_JSON = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)
_FALTA = object()


@dataclass(frozen=True)
class ResultadoMetrica:
    nombre: str
    puntaje: float
    aprobado: bool
    detalle: str = ""


@dataclass(frozen=True)
class Contexto:
    """Lo que necesita el juez: el proveedor, el modelo y la pregunta original."""

    proveedor: Proveedor | None = None
    modelo: str = ""
    prompt: str = ""


def nombre_de(metrica: Metrica) -> str:
    if isinstance(metrica, CampoIgual | NumeroCercano):
        return f"{metrica.tipo}:{metrica.campo}"
    return metrica.tipo


def normalizar(texto: str) -> str:
    """Minúsculas, sin acentos y con espacios colapsados."""
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return " ".join(sin_acentos.casefold().split())


def leer_json(texto: str) -> Any:
    """Interpreta la salida como JSON, aceptando un bloque ```json ... ```."""
    limpio = texto.strip()
    m = _BLOQUE_JSON.match(limpio)
    if m:
        limpio = m.group(1)
    return json.loads(limpio)


def _campo(datos: Any, ruta: str) -> Any:
    actual = datos
    for parte in ruta.split("."):
        if isinstance(actual, dict) and parte in actual:
            actual = actual[parte]
        elif isinstance(actual, list) and parte.isdigit() and int(parte) < len(actual):
            actual = actual[int(parte)]
        else:
            return _FALTA
    return actual


def _iguales(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return normalizar(a) == normalizar(b)
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return float(a) == float(b)
    return bool(a == b)


def _bool(nombre: str, ok: bool, detalle: str = "") -> ResultadoMetrica:
    return ResultadoMetrica(nombre, 1.0 if ok else 0.0, ok, "" if ok else detalle)


def _corto(valor: Any) -> str:
    texto = json.dumps(valor, ensure_ascii=False) if not isinstance(valor, str) else repr(valor)
    return texto if len(texto) <= 60 else texto[:57] + "..."


async def evaluar(metrica: Metrica, salida: str, caso: Caso, ctx: Contexto) -> ResultadoMetrica:
    nombre = nombre_de(metrica)
    match metrica:
        case Exacto():
            esperado = str(caso.esperado)
            ok = (
                normalizar(salida) == normalizar(esperado)
                if metrica.ignorar_mayusculas
                else salida.strip() == esperado.strip()
            )
            return _bool(nombre, ok, f"se esperaba {_corto(esperado)}")
        case Contiene():
            valores = metrica.valores or _como_lista(caso.esperado)
            if not valores:
                return _bool(nombre, False, "el caso no define qué debe contener")
            texto = normalizar(salida)
            hallados = [v for v in valores if normalizar(v) in texto]
            if metrica.modo == "alguno":
                return _bool(nombre, bool(hallados), f"no aparece ninguno de {valores}")
            faltan = [v for v in valores if v not in hallados]
            puntaje = len(hallados) / len(valores)
            return ResultadoMetrica(
                nombre, puntaje, not faltan, f"faltan {faltan}" if faltan else ""
            )
        case NoContiene():
            texto = normalizar(salida)
            presentes = [v for v in metrica.valores if normalizar(v) in texto]
            return _bool(nombre, not presentes, f"aparece {presentes}")
        case Regex():
            ok = re.search(metrica.patron, salida, re.MULTILINE) is not None
            return _bool(nombre, ok, f"no coincide con /{metrica.patron}/")
        case JsonValido():
            try:
                leer_json(salida)
            except json.JSONDecodeError as exc:
                return _bool(nombre, False, f"JSON inválido: {exc.msg} (columna {exc.colno})")
            return _bool(nombre, True)
        case CampoIgual():
            return _campo_igual(nombre, metrica.campo, salida, caso)
        case NumeroCercano():
            return _numero_cercano(nombre, metrica, salida, caso)
        case LongitudMaxima():
            palabras = len(salida.split())
            return _bool(
                nombre,
                palabras <= metrica.palabras,
                f"{palabras} palabras (máximo {metrica.palabras})",
            )
        case Juez():
            return await _juez(nombre, metrica, salida, caso, ctx)
    raise AssertionError(f"métrica sin implementar: {metrica!r}")  # pragma: no cover


def _como_lista(esperado: Any) -> list[str]:
    if isinstance(esperado, str):
        return [esperado]
    if isinstance(esperado, list):
        return [str(v) for v in esperado]
    return []


def _esperado_de(campo: str, caso: Caso) -> Any:
    if not isinstance(caso.esperado, dict):
        return _FALTA
    return _campo(caso.esperado, campo)


def _campo_igual(nombre: str, campo: str, salida: str, caso: Caso) -> ResultadoMetrica:
    esperado = _esperado_de(campo, caso)
    if esperado is _FALTA:
        return _bool(nombre, False, f"el caso no define esperado.{campo}")
    try:
        datos = leer_json(salida)
    except json.JSONDecodeError:
        return _bool(nombre, False, "la salida no es JSON")
    obtenido = _campo(datos, campo)
    if obtenido is _FALTA:
        return _bool(nombre, False, f"falta el campo '{campo}'")
    return _bool(
        nombre, _iguales(obtenido, esperado), f"{_corto(obtenido)} en vez de {_corto(esperado)}"
    )


def _numero_cercano(
    nombre: str, metrica: NumeroCercano, salida: str, caso: Caso
) -> ResultadoMetrica:
    esperado = _esperado_de(metrica.campo, caso)
    try:
        datos = leer_json(salida)
    except json.JSONDecodeError:
        return _bool(nombre, False, "la salida no es JSON")
    obtenido = _campo(datos, metrica.campo)
    try:
        a, b = float(obtenido), float(esperado)
    except (TypeError, ValueError):
        return _bool(nombre, False, f"{_corto(obtenido)} no es un número comparable")
    return _bool(
        nombre, abs(a - b) <= metrica.tolerancia, f"{a:g} en vez de {b:g} ± {metrica.tolerancia:g}"
    )


PROMPT_JUEZ = """Eres un evaluador estricto. Califica la RESPUESTA de un asistente según la RÚBRICA.

RÚBRICA:
{rubrica}

SOLICITUD ORIGINAL:
{prompt}

RESPUESTA A EVALUAR:
{salida}
{referencia}
Devuelve solo JSON con esta forma: {{"puntaje": <entero del 1 al 5>, "razon": "<una oración>"}}
1 = no cumple, 3 = cumple a medias, 5 = cumple por completo."""


async def _juez(
    nombre: str, metrica: Juez, salida: str, caso: Caso, ctx: Contexto
) -> ResultadoMetrica:
    if ctx.proveedor is None:
        return _bool(nombre, False, "no hay proveedor para el juez")
    referencia = ""
    if caso.esperado is not None:
        datos = "; ".join(_como_lista(caso.esperado)) or json.dumps(
            caso.esperado, ensure_ascii=False
        )
        referencia = f"\nREFERENCIA (lo que una buena respuesta debería incluir):\n{datos}\n"
    solicitud = Solicitud(
        modelo=ctx.modelo,
        prompt=PROMPT_JUEZ.format(
            rubrica=metrica.rubrica, prompt=ctx.prompt, salida=salida, referencia=referencia
        ),
        temperatura=0.0,
        max_tokens=256,
        json=True,
    )
    try:
        generacion = await ctx.proveedor.generar(solicitud)
        veredicto = leer_json(generacion.texto)
        puntaje = int(veredicto["puntaje"])
        razon = str(veredicto.get("razon", ""))
    except ErrorProveedor:
        raise
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return _bool(nombre, False, "el juez no devolvió un veredicto válido")
    puntaje = min(5, max(1, puntaje))
    return ResultadoMetrica(
        nombre, (puntaje - 1) / 4, puntaje >= metrica.umbral, f"{puntaje}/5: {razon}"
    )
