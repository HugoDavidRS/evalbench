"""Historial de corridas en SQLite y exportación a JSON."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from evalbench.metricas import ResultadoMetrica
from evalbench.runner import Corrida, ResultadoCaso

ESQUEMA = """
CREATE TABLE IF NOT EXISTS corridas (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    suite     TEXT NOT NULL,
    prompt    TEXT NOT NULL,
    modelo    TEXT NOT NULL,
    creada    TEXT NOT NULL,
    etiqueta  TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS resultados (
    corrida_id     INTEGER NOT NULL REFERENCES corridas(id) ON DELETE CASCADE,
    caso_id        TEXT NOT NULL,
    salida         TEXT NOT NULL,
    metricas       TEXT NOT NULL,
    latencia_ms    REAL NOT NULL,
    tokens_entrada INTEGER NOT NULL,
    tokens_salida  INTEGER NOT NULL,
    error          TEXT NOT NULL,
    PRIMARY KEY (corrida_id, caso_id)
);
CREATE INDEX IF NOT EXISTS corridas_por_suite ON corridas(suite, creada);
"""

VERSION_FORMATO = 1


class ErrorAlmacen(Exception):
    pass


class Almacen:
    def __init__(self, ruta: str | Path) -> None:
        self.ruta = Path(ruta)
        if str(ruta) != ":memory:":
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(ruta), check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA foreign_keys = ON")
        self._con.executescript(ESQUEMA)

    def cerrar(self) -> None:
        self._con.close()

    def __enter__(self) -> Almacen:
        return self

    def __exit__(self, *_: object) -> None:
        self.cerrar()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._con:
            yield self._con

    def guardar(self, corrida: Corrida) -> int:
        with self._tx() as con:
            cur = con.execute(
                "INSERT INTO corridas (suite, prompt, modelo, creada, etiqueta) "
                "VALUES (?, ?, ?, ?, ?)",
                (corrida.suite, corrida.prompt, corrida.modelo, corrida.creada, corrida.etiqueta),
            )
            corrida_id = int(cur.lastrowid or 0)
            con.executemany(
                "INSERT INTO resultados VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        corrida_id,
                        r.caso_id,
                        r.salida,
                        json.dumps([asdict(m) for m in r.metricas], ensure_ascii=False),
                        r.latencia_ms,
                        r.tokens_entrada,
                        r.tokens_salida,
                        r.error,
                    )
                    for r in corrida.resultados
                ],
            )
        corrida.id = corrida_id
        return corrida_id

    def obtener(self, corrida_id: int) -> Corrida:
        fila = self._con.execute("SELECT * FROM corridas WHERE id = ?", (corrida_id,)).fetchone()
        if fila is None:
            raise ErrorAlmacen(f"no existe la corrida {corrida_id}")
        filas = self._con.execute(
            "SELECT * FROM resultados WHERE corrida_id = ? ORDER BY rowid", (corrida_id,)
        ).fetchall()
        resultados = [
            ResultadoCaso(
                caso_id=r["caso_id"],
                salida=r["salida"],
                metricas=[ResultadoMetrica(**m) for m in json.loads(r["metricas"])],
                latencia_ms=r["latencia_ms"],
                tokens_entrada=r["tokens_entrada"],
                tokens_salida=r["tokens_salida"],
                error=r["error"],
            )
            for r in filas
        ]
        return Corrida(
            suite=fila["suite"],
            prompt=fila["prompt"],
            modelo=fila["modelo"],
            resultados=resultados,
            creada=fila["creada"],
            etiqueta=fila["etiqueta"],
            id=fila["id"],
        )

    def listar(self, suite: str | None = None, limite: int = 50) -> list[Corrida]:
        consulta = "SELECT id FROM corridas"
        parametros: tuple[Any, ...] = ()
        if suite:
            consulta += " WHERE suite = ?"
            parametros = (suite,)
        consulta += " ORDER BY id DESC LIMIT ?"
        ids = [r["id"] for r in self._con.execute(consulta, (*parametros, limite)).fetchall()]
        return [self.obtener(i) for i in ids]

    def suites(self) -> list[str]:
        filas = self._con.execute("SELECT DISTINCT suite FROM corridas ORDER BY suite").fetchall()
        return [f["suite"] for f in filas]

    def borrar(self, corrida_id: int) -> None:
        with self._tx() as con:
            cur = con.execute("DELETE FROM corridas WHERE id = ?", (corrida_id,))
        if cur.rowcount == 0:
            raise ErrorAlmacen(f"no existe la corrida {corrida_id}")


def a_json(corrida: Corrida) -> dict[str, Any]:
    return {
        "formato": VERSION_FORMATO,
        "suite": corrida.suite,
        "prompt": corrida.prompt,
        "modelo": corrida.modelo,
        "creada": corrida.creada,
        "etiqueta": corrida.etiqueta,
        "resumen": {
            "casos": corrida.total,
            "aprobados": corrida.aprobados,
            "tasa_aprobacion": round(corrida.tasa_aprobacion, 4),
            "puntaje_medio": round(corrida.puntaje_medio, 4),
            "errores": corrida.errores,
            "latencia_p50_ms": round(corrida.latencia(50), 1),
            "latencia_p95_ms": round(corrida.latencia(95), 1),
            "tokens_entrada": corrida.tokens_entrada,
            "tokens_salida": corrida.tokens_salida,
        },
        "resultados": [
            {
                "caso_id": r.caso_id,
                "aprobado": r.aprobado,
                "puntaje": round(r.puntaje, 4),
                "salida": r.salida,
                "metricas": [asdict(m) for m in r.metricas],
                "latencia_ms": round(r.latencia_ms, 1),
                "tokens_entrada": r.tokens_entrada,
                "tokens_salida": r.tokens_salida,
                "error": r.error,
            }
            for r in corrida.resultados
        ],
    }


def desde_json(datos: dict[str, Any]) -> Corrida:
    if datos.get("formato") != VERSION_FORMATO:
        raise ErrorAlmacen("formato de corrida no reconocido")
    try:
        return Corrida(
            suite=datos["suite"],
            prompt=datos["prompt"],
            modelo=datos["modelo"],
            creada=datos["creada"],
            etiqueta=datos.get("etiqueta", ""),
            resultados=[
                ResultadoCaso(
                    caso_id=r["caso_id"],
                    salida=r["salida"],
                    metricas=[ResultadoMetrica(**m) for m in r["metricas"]],
                    latencia_ms=r["latencia_ms"],
                    tokens_entrada=r["tokens_entrada"],
                    tokens_salida=r["tokens_salida"],
                    error=r["error"],
                )
                for r in datos["resultados"]
            ],
        )
    except (KeyError, TypeError) as exc:
        raise ErrorAlmacen(f"corrida incompleta: falta {exc}") from exc


def leer_archivo(ruta: str | Path) -> Corrida:
    try:
        return desde_json(json.loads(Path(ruta).read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        raise ErrorAlmacen(f"no se pudo leer {ruta}: {exc}") from exc


def escribir_archivo(corrida: Corrida, ruta: str | Path) -> None:
    texto = json.dumps(a_json(corrida), ensure_ascii=False, indent=2) + "\n"
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    Path(ruta).write_text(texto, encoding="utf-8", newline="\n")
