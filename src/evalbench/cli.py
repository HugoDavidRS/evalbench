"""Interfaz de línea de comandos."""

from __future__ import annotations

import asyncio
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn
from rich.table import Table

from evalbench import __version__
from evalbench.almacen import Almacen, ErrorAlmacen, escribir_archivo, leer_archivo
from evalbench.config import clave_gemini, ruta_db
from evalbench.providers.base import ErrorProveedor, Proveedor
from evalbench.providers.casete import ProveedorConCasete
from evalbench.reporte import pct
from evalbench.runner import ConReintentos, Corrida, Ritmo, ejecutar
from evalbench.suite import SuiteError, cargar_suite

app = typer.Typer(
    help="Banco de evaluación de LLM: corre suites, guarda el historial y detecta regresiones.",
    no_args_is_help=True,
    add_completion=False,
)
con = Console(highlight=False)
err = Console(stderr=True, highlight=False)

DbOpcion = Annotated[Path | None, typer.Option("--db", help="Base SQLite del historial.")]


class ModoCasete(StrEnum):
    grabar = "grabar"
    reproducir = "reproducir"


def _fallar(mensaje: str, codigo: int = 2) -> typer.Exit:
    err.print(f"[red]error:[/red] {mensaje}")
    return typer.Exit(codigo)


def _almacen(db: Path | None) -> Almacen:
    return Almacen(db or ruta_db())


def _version(valor: bool) -> None:
    if valor:
        con.print(f"evalbench {__version__}")
        raise typer.Exit()


@app.callback()
def principal(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version, is_eager=True, help="Muestra la versión."),
    ] = False,
) -> None:
    """Banco de evaluación de LLM."""


def _proveedor(
    casete: Path | None, modo: ModoCasete
) -> tuple[Proveedor, ProveedorConCasete | None]:
    from evalbench.providers.gemini import ProveedorGemini

    if casete is not None and modo is ModoCasete.reproducir:
        cas = ProveedorConCasete(casete, "reproducir")
        return cas, cas
    real = ProveedorGemini(clave_gemini())
    if casete is not None:
        cas = ProveedorConCasete(casete, "grabar", real)
        return cas, cas
    return real, None


@app.command()
def run(
    suite: Annotated[Path, typer.Argument(help="Archivo YAML de la suite.")],
    prompt: Annotated[str, typer.Option("--prompt", "-p", help="Versión del prompt.")],
    modelo: Annotated[str | None, typer.Option(help="Modelo (por defecto el de la suite).")] = None,
    casete: Annotated[
        Path | None, typer.Option(help="Casete JSONL para grabar o reproducir respuestas.")
    ] = None,
    modo: Annotated[ModoCasete, typer.Option(help="Qué hacer con el casete.")] = ModoCasete.grabar,
    concurrencia: Annotated[int, typer.Option(min=1, max=64)] = 4,
    rpm: Annotated[float, typer.Option(help="Solicitudes por minuto (0 = sin límite).")] = 15,
    solo: Annotated[
        list[str] | None, typer.Option(help="Solo estos casos (se puede repetir).")
    ] = None,
    etiqueta: Annotated[str, typer.Option(help="Nota libre, por ejemplo el commit.")] = "",
    exportar: Annotated[
        Path | None, typer.Option(help="Guarda también la corrida en JSON.")
    ] = None,
    minimo: Annotated[
        float | None, typer.Option(help="Sale con código 1 si la tasa de aprobación queda debajo.")
    ] = None,
    db: DbOpcion = None,
) -> None:
    """Corre una suite con una versión de prompt y guarda el resultado."""
    try:
        s = cargar_suite(suite)
        s.render(prompt, s.casos[0])
        casos = [c for c in s.casos if not solo or c.id in solo]
        if not casos:
            raise _fallar("ningún caso coincide con --solo")
        base, cas = _proveedor(casete, modo)
    except (SuiteError, ErrorProveedor) as exc:
        raise _fallar(str(exc)) from exc

    usa_red = cas is None or modo is ModoCasete.grabar
    envoltura = ConReintentos(base, Ritmo(rpm if usa_red else 0))
    columnas = (
        TextColumn("{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
    )
    with Progress(*columnas, console=err, transient=True, disable=not err.is_terminal) as barra:
        tarea = barra.add_task(f"{s.nombre} · {prompt}", total=len(casos))
        corrida = asyncio.run(
            ejecutar(
                s,
                prompt,
                envoltura,
                modelo=modelo,
                concurrencia=concurrencia,
                casos=casos,
                etiqueta=etiqueta,
                al_terminar_caso=lambda _r: barra.advance(tarea),
            )
        )
    with _almacen(db) as almacen:
        almacen.guardar(corrida)
    _imprimir_corrida(corrida)
    if cas is not None:
        con.print(f"casete: {cas.aciertos} reproducidas, {cas.nuevas} nuevas")
    if envoltura.reintentos:
        con.print(f"reintentos por límite de cuota o red: {envoltura.reintentos}")
    if exportar:
        escribir_archivo(corrida, exportar)
        con.print(f"exportada a {exportar}")
    if corrida.errores == corrida.total:
        raise _fallar(f"todos los casos fallaron: {corrida.resultados[0].error}", 1)
    if minimo is not None and corrida.tasa_aprobacion < minimo:
        raise _fallar(f"tasa de aprobación {pct(corrida.tasa_aprobacion)} < {pct(minimo)}", 1)


def _imprimir_corrida(c: Corrida, detalle: bool = False) -> None:
    tabla = Table(title=f"Corrida #{c.id} · {c.suite} · prompt {c.prompt} · {c.modelo}")
    for col in ("Casos", "Aprobados", "Tasa", "Puntaje", "p50", "p95", "Tokens ent/sal"):
        tabla.add_column(col, justify="right")
    tabla.add_row(
        str(c.total),
        str(c.aprobados),
        pct(c.tasa_aprobacion),
        f"{c.puntaje_medio:.3f}",
        f"{c.latencia(50):.0f} ms",
        f"{c.latencia(95):.0f} ms",
        f"{c.tokens_entrada:,} / {c.tokens_salida:,}",
    )
    con.print(tabla)

    metricas = Table(title="Por métrica", title_justify="left")
    metricas.add_column("Métrica")
    metricas.add_column("Aprobación", justify="right")
    for nombre, tasa in sorted(c.por_metrica().items(), key=lambda kv: kv[1]):
        color = "green" if tasa >= 0.95 else "yellow" if tasa >= 0.8 else "red"
        metricas.add_row(nombre, f"[{color}]{pct(tasa)}[/{color}]")
    con.print(metricas)

    malos = [r for r in c.resultados if not r.aprobado]
    if malos:
        fallos = Table(title=f"Casos reprobados ({len(malos)})", title_justify="left")
        fallos.add_column("Caso", style="bold")
        fallos.add_column("Motivo")
        for r in malos if detalle else malos[:8]:
            motivo = r.error or "; ".join(
                f"{m.nombre}: {m.detalle}" for m in r.metricas if not m.aprobado
            )
            fallos.add_row(r.caso_id, motivo)
        con.print(fallos)
        if not detalle and len(malos) > 8:
            con.print(f"... y {len(malos) - 8} más (evalbench ver {c.id})")


@app.command()
def corridas(
    suite: Annotated[str | None, typer.Option(help="Filtra por suite.")] = None,
    limite: Annotated[int, typer.Option(min=1)] = 20,
    db: DbOpcion = None,
) -> None:
    """Lista las corridas guardadas, de la más reciente a la más vieja."""
    with _almacen(db) as almacen:
        lista = almacen.listar(suite, limite)
    if not lista:
        con.print("Todavía no hay corridas. Empieza con: evalbench run SUITE --prompt NOMBRE")
        return
    tabla = Table()
    for col, just in (
        ("#", "right"),
        ("Fecha (UTC)", "left"),
        ("Suite", "left"),
        ("Prompt", "left"),
        ("Modelo", "left"),
        ("Tasa", "right"),
        ("Puntaje", "right"),
        ("Etiqueta", "left"),
    ):
        tabla.add_column(col, justify=just)  # type: ignore[arg-type]
    for c in lista:
        tabla.add_row(
            str(c.id),
            c.creada.replace("T", " ")[:16],
            c.suite,
            c.prompt,
            c.modelo,
            pct(c.tasa_aprobacion),
            f"{c.puntaje_medio:.3f}",
            c.etiqueta,
        )
    con.print(tabla)


@app.command()
def ver(corrida: Annotated[int, typer.Argument()], db: DbOpcion = None) -> None:
    """Muestra una corrida con todos sus casos reprobados."""
    try:
        with _almacen(db) as almacen:
            c = almacen.obtener(corrida)
    except ErrorAlmacen as exc:
        raise _fallar(str(exc)) from exc
    _imprimir_corrida(c, detalle=True)


@app.command("exportar")
def exportar_cmd(
    corrida: Annotated[int, typer.Argument()],
    salida: Annotated[Path, typer.Argument(help="Archivo JSON de destino.")],
    db: DbOpcion = None,
) -> None:
    """Exporta una corrida a JSON (por ejemplo, para guardarla como línea base)."""
    try:
        with _almacen(db) as almacen:
            escribir_archivo(almacen.obtener(corrida), salida)
    except ErrorAlmacen as exc:
        raise _fallar(str(exc)) from exc
    con.print(f"corrida #{corrida} exportada a {salida}")


@app.command("importar")
def importar_cmd(archivo: Annotated[Path, typer.Argument()], db: DbOpcion = None) -> None:
    """Agrega al historial una corrida exportada."""
    try:
        corrida_ = leer_archivo(archivo)
        with _almacen(db) as almacen:
            corrida_id = almacen.guardar(corrida_)
    except ErrorAlmacen as exc:
        raise _fallar(str(exc)) from exc
    con.print(f"importada como corrida #{corrida_id}")


@app.command()
def validar(suites: Annotated[list[Path], typer.Argument(help="Uno o más YAML.")]) -> None:
    """Revisa que las suites sean válidas sin llamar al modelo."""
    con_error = False
    for ruta in suites:
        try:
            s = cargar_suite(ruta)
        except SuiteError as exc:
            err.print(f"[red]✗[/red] {exc}")
            con_error = True
            continue
        con.print(
            f"[green]✓[/green] {ruta}: {len(s.casos)} casos, prompts {', '.join(sorted(s.prompts))}"
        )
    if con_error:
        raise typer.Exit(1)
