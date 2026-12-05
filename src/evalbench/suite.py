"""Definición de suites de evaluación en YAML."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

_VARIABLE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


class SuiteError(Exception):
    """La suite no se pudo leer o no es válida."""


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Exacto(_Estricto):
    tipo: Literal["exacto"]
    ignorar_mayusculas: bool = True


class Contiene(_Estricto):
    """Sin `valores`, usa lo que diga `esperado` en el caso (texto o lista)."""

    tipo: Literal["contiene"]
    valores: list[str] | None = Field(default=None, min_length=1)
    modo: Literal["todos", "alguno"] = "todos"


class NoContiene(_Estricto):
    tipo: Literal["no_contiene"]
    valores: list[str] = Field(min_length=1)


class Regex(_Estricto):
    tipo: Literal["regex"]
    patron: str

    @field_validator("patron")
    @classmethod
    def _compila(cls, valor: str) -> str:
        try:
            re.compile(valor)
        except re.error as exc:
            raise ValueError(f"regex inválida: {exc}") from exc
        return valor


class JsonValido(_Estricto):
    tipo: Literal["json_valido"]


class CampoIgual(_Estricto):
    tipo: Literal["campo_igual"]
    campo: str


class NumeroCercano(_Estricto):
    tipo: Literal["numero_cercano"]
    campo: str
    tolerancia: float = Field(ge=0)


class LongitudMaxima(_Estricto):
    tipo: Literal["longitud_maxima"]
    palabras: int = Field(gt=0)


class Juez(_Estricto):
    tipo: Literal["juez"]
    rubrica: str
    umbral: int = Field(default=4, ge=1, le=5)


Metrica = Annotated[
    Exacto
    | Contiene
    | NoContiene
    | Regex
    | JsonValido
    | CampoIgual
    | NumeroCercano
    | LongitudMaxima
    | Juez,
    Field(discriminator="tipo"),
]


class Caso(_Estricto):
    id: str = Field(pattern=r"^[A-Za-z0-9_.-]+$")
    entradas: dict[str, str]
    esperado: Any = None
    metricas: list[Metrica] | None = None
    etiquetas: list[str] = []


class Suite(_Estricto):
    nombre: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    descripcion: str = ""
    modelo: str = "gemini-3.1-flash-lite"
    temperatura: float = Field(default=0.0, ge=0, le=2)
    max_tokens: int = Field(default=1024, gt=0)
    salida: Literal["texto", "json"] = "texto"
    sistema: str = ""
    prompts: dict[str, str] = Field(min_length=1)
    metricas: list[Metrica] = Field(min_length=1)
    casos: list[Caso] = Field(min_length=1)

    @model_validator(mode="after")
    def _coherencia(self) -> Suite:
        ids = [c.id for c in self.casos]
        repetidos = sorted({i for i in ids if ids.count(i) > 1})
        if repetidos:
            raise ValueError(f"ids de caso repetidos: {', '.join(repetidos)}")
        for nombre, plantilla in self.prompts.items():
            variables = set(_VARIABLE.findall(plantilla))
            for caso in self.casos:
                faltan = variables - caso.entradas.keys()
                if faltan:
                    raise ValueError(
                        f"el prompt '{nombre}' usa {sorted(faltan)} "
                        f"y el caso '{caso.id}' no los define"
                    )
        return self

    def metricas_de(self, caso: Caso) -> list[Metrica]:
        return list(caso.metricas) if caso.metricas is not None else list(self.metricas)

    def render(self, prompt: str, caso: Caso) -> str:
        if prompt not in self.prompts:
            disponibles = ", ".join(sorted(self.prompts))
            raise SuiteError(f"la suite no tiene el prompt '{prompt}' (hay: {disponibles})")
        return _VARIABLE.sub(lambda m: caso.entradas[m.group(1)], self.prompts[prompt])


def cargar_suite(ruta: str | Path) -> Suite:
    """Lee una suite. Los prompts que terminan en .txt o .md se leen desde archivo."""
    ruta = Path(ruta)
    try:
        datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SuiteError(f"no se pudo leer {ruta}: {exc.strerror}") from exc
    except yaml.YAMLError as exc:
        raise SuiteError(f"{ruta} no es YAML válido: {exc}") from exc
    if not isinstance(datos, dict):
        raise SuiteError(f"{ruta}: se esperaba un mapa en la raíz")

    prompts = datos.get("prompts")
    if isinstance(prompts, dict):
        for nombre, valor in list(prompts.items()):
            if (
                isinstance(valor, str)
                and valor.strip().endswith((".txt", ".md"))
                and "\n" not in valor
            ):
                archivo = ruta.parent / valor.strip()
                try:
                    prompts[nombre] = archivo.read_text(encoding="utf-8")
                except OSError as exc:
                    raise SuiteError(
                        f"no se pudo leer el prompt {archivo}: {exc.strerror}"
                    ) from exc
    try:
        return Suite.model_validate(datos)
    except ValidationError as exc:
        lineas = []
        for err in exc.errors():
            lugar = ".".join(str(p) for p in err["loc"]) or "(raíz)"
            lineas.append(f"  {lugar}: {err['msg']}")
        raise SuiteError(f"{ruta} no es una suite válida:\n" + "\n".join(lineas)) from exc
