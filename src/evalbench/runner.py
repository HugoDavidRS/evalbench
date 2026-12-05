"""Ejecuta una suite contra un proveedor, con concurrencia, ritmo y reintentos."""

from __future__ import annotations

import asyncio
import random
import statistics
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from evalbench.metricas import Contexto, ResultadoMetrica, evaluar
from evalbench.providers.base import (
    ErrorProveedor,
    ErrorReintentable,
    Generacion,
    Proveedor,
    Solicitud,
)
from evalbench.suite import Caso, Suite


@dataclass(frozen=True)
class ResultadoCaso:
    caso_id: str
    salida: str
    metricas: list[ResultadoMetrica]
    latencia_ms: float = 0.0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    error: str = ""

    @property
    def aprobado(self) -> bool:
        return not self.error and all(m.aprobado for m in self.metricas)

    @property
    def puntaje(self) -> float:
        if self.error or not self.metricas:
            return 0.0
        return sum(m.puntaje for m in self.metricas) / len(self.metricas)


@dataclass
class Corrida:
    suite: str
    prompt: str
    modelo: str
    resultados: list[ResultadoCaso]
    creada: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    etiqueta: str = ""
    id: int | None = None

    @property
    def total(self) -> int:
        return len(self.resultados)

    @property
    def aprobados(self) -> int:
        return sum(r.aprobado for r in self.resultados)

    @property
    def tasa_aprobacion(self) -> float:
        return self.aprobados / self.total if self.total else 0.0

    @property
    def puntaje_medio(self) -> float:
        return statistics.fmean(r.puntaje for r in self.resultados) if self.resultados else 0.0

    @property
    def errores(self) -> int:
        return sum(bool(r.error) for r in self.resultados)

    def latencia(self, percentil: float) -> float:
        valores = sorted(r.latencia_ms for r in self.resultados if not r.error)
        if not valores:
            return 0.0
        k = min(len(valores) - 1, max(0, round(percentil / 100 * (len(valores) - 1))))
        return valores[k]

    @property
    def tokens_entrada(self) -> int:
        return sum(r.tokens_entrada for r in self.resultados)

    @property
    def tokens_salida(self) -> int:
        return sum(r.tokens_salida for r in self.resultados)

    def por_metrica(self) -> dict[str, float]:
        """Tasa de aprobación de cada métrica entre los casos que la usan."""
        conteo: dict[str, list[bool]] = {}
        for r in self.resultados:
            for m in r.metricas:
                conteo.setdefault(m.nombre, []).append(m.aprobado)
        return {k: sum(v) / len(v) for k, v in conteo.items()}


class Ritmo:
    """Limita las solicitudes por minuto repartiéndolas de forma pareja."""

    def __init__(self, por_minuto: float, reloj: Callable[[], float] = time.monotonic) -> None:
        self._intervalo = 60.0 / por_minuto if por_minuto > 0 else 0.0
        self._siguiente = 0.0
        self._reloj = reloj
        self._candado = asyncio.Lock()

    async def esperar(self) -> None:
        if not self._intervalo:
            return
        async with self._candado:
            ahora = self._reloj()
            espera = self._siguiente - ahora
            self._siguiente = max(ahora, self._siguiente) + self._intervalo
        if espera > 0:
            await asyncio.sleep(espera)


class ConReintentos:
    """Envuelve un proveedor: ritmo por minuto y reintentos con espera exponencial."""

    def __init__(
        self,
        interno: Proveedor,
        ritmo: Ritmo | None = None,
        intentos: int = 6,
        espera_base: float = 2.0,
        dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._interno = interno
        self._ritmo = ritmo
        self._intentos = intentos
        self._espera_base = espera_base
        self._dormir = dormir
        self.reintentos = 0

    async def generar(self, solicitud: Solicitud) -> Generacion:
        for intento in range(1, self._intentos + 1):
            if self._ritmo:
                await self._ritmo.esperar()
            try:
                return await self._interno.generar(solicitud)
            except ErrorReintentable as exc:
                if intento == self._intentos:
                    raise
                self.reintentos += 1
                espera = exc.espera_sugerida or min(60.0, self._espera_base * 2 ** (intento - 1))
                await self._dormir(espera * (1 + random.uniform(0, 0.25)))
        raise AssertionError("inalcanzable")  # pragma: no cover


Progreso = Callable[[ResultadoCaso], None]


async def ejecutar(
    suite: Suite,
    prompt: str,
    proveedor: Proveedor,
    *,
    modelo: str | None = None,
    juez: Proveedor | None = None,
    concurrencia: int = 4,
    casos: list[Caso] | None = None,
    al_terminar_caso: Progreso | None = None,
    etiqueta: str = "",
) -> Corrida:
    modelo = modelo or suite.modelo
    seleccion = casos if casos is not None else list(suite.casos)
    semaforo = asyncio.Semaphore(max(1, concurrencia))

    async def uno(caso: Caso) -> ResultadoCaso:
        texto_prompt = suite.render(prompt, caso)
        solicitud = Solicitud(
            modelo=modelo,
            prompt=texto_prompt,
            sistema=suite.sistema,
            temperatura=suite.temperatura,
            max_tokens=suite.max_tokens,
            json=suite.salida == "json",
        )
        async with semaforo:
            try:
                gen = await proveedor.generar(solicitud)
                contexto_juez = (
                    f"{suite.sistema}\n\n{texto_prompt}" if suite.sistema else texto_prompt
                )
                ctx = Contexto(proveedor=juez or proveedor, modelo=modelo, prompt=contexto_juez)
                metricas = [await evaluar(m, gen.texto, caso, ctx) for m in suite.metricas_de(caso)]
            except ErrorProveedor as exc:
                resultado = ResultadoCaso(caso.id, "", [], error=str(exc))
            else:
                resultado = ResultadoCaso(
                    caso.id,
                    gen.texto,
                    metricas,
                    gen.latencia_ms,
                    gen.tokens_entrada,
                    gen.tokens_salida,
                )
        if al_terminar_caso:
            al_terminar_caso(resultado)
        return resultado

    resultados = await asyncio.gather(*(uno(c) for c in seleccion))
    return Corrida(suite.nombre, prompt, modelo, list(resultados), etiqueta=etiqueta)
