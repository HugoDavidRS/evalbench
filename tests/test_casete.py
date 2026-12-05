import json
from pathlib import Path

import pytest

from evalbench.providers.base import ErrorProveedor, Solicitud
from evalbench.providers.casete import CaseteIncompleto, ProveedorConCasete
from tests.conftest import Guionado


async def test_graba_y_luego_reproduce(tmp_path: Path) -> None:
    ruta = tmp_path / "c" / "casete.jsonl"
    real = Guionado(lambda s: f"respuesta a {s.prompt}")
    grabador = ProveedorConCasete(ruta, "grabar", real)
    g1 = await grabador.generar(Solicitud("m", "hola"))
    g2 = await grabador.generar(Solicitud("m", "hola"))
    assert g1.texto == g2.texto == "respuesta a hola"
    assert len(real.solicitudes) == 1
    assert (grabador.nuevas, grabador.aciertos) == (1, 1)
    assert not g1.desde_casete
    assert g2.desde_casete

    lector = ProveedorConCasete(ruta, "reproducir")
    g = await lector.generar(Solicitud("m", "hola"))
    assert g.texto == "respuesta a hola"
    assert g.tokens_entrada == 10
    with pytest.raises(CaseteIncompleto, match="vuelve a grabarlo"):
        await lector.generar(Solicitud("m", "otra"))


def test_la_huella_distingue_cada_parametro() -> None:
    base = Solicitud("m", "p")
    variantes = [
        Solicitud("m2", "p"),
        Solicitud("m", "p2"),
        Solicitud("m", "p", sistema="s"),
        Solicitud("m", "p", temperatura=0.5),
        Solicitud("m", "p", max_tokens=10),
        Solicitud("m", "p", json=True),
    ]
    assert len({base.huella(), *(v.huella() for v in variantes)}) == 7


def test_linea_danada(tmp_path: Path) -> None:
    ruta = tmp_path / "c.jsonl"
    ruta.write_text(json.dumps({"huella": "a", "texto": "x"}) + "\n\n{roto\n", encoding="utf-8")
    with pytest.raises(ErrorProveedor, match=r"c\.jsonl:3"):
        ProveedorConCasete(ruta, "reproducir")


def test_grabar_necesita_proveedor(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="proveedor real"):
        ProveedorConCasete(tmp_path / "c.jsonl", "grabar")
