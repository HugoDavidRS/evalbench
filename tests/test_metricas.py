import json

import pytest

from evalbench.metricas import Contexto, evaluar, leer_json, normalizar
from evalbench.providers.base import Solicitud
from evalbench.suite import (
    CampoIgual,
    Caso,
    Contiene,
    Exacto,
    JsonValido,
    Juez,
    LongitudMaxima,
    NoContiene,
    NumeroCercano,
    Regex,
)
from tests.conftest import Guionado, SiempreFalla


def caso(esperado: object = None) -> Caso:
    return Caso(id="x", entradas={}, esperado=esperado)


def test_normalizar_quita_acentos_mayusculas_y_espacios() -> None:
    assert normalizar("  Facturación   ÁGIL ") == "facturacion agil"


def test_leer_json_acepta_bloque_de_codigo() -> None:
    assert leer_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert leer_json('  {"a": 1} ') == {"a": 1}


async def test_exacto() -> None:
    ctx = Contexto()
    assert (await evaluar(Exacto(tipo="exacto"), " SÍ ", caso("si"), ctx)).aprobado
    estricto = Exacto(tipo="exacto", ignorar_mayusculas=False)
    r = await evaluar(estricto, "Si", caso("si"), ctx)
    assert not r.aprobado
    assert "se esperaba 'si'" in r.detalle


async def test_contiene_todos_alguno_y_desde_esperado() -> None:
    ctx = Contexto()
    todos = Contiene(tipo="contiene", valores=["30 días", "etiquetas"])
    r = await evaluar(todos, "Tiene 30 dias.", caso(), ctx)
    assert not r.aprobado
    assert r.puntaje == 0.5
    assert "etiquetas" in r.detalle
    alguno = Contiene(tipo="contiene", valores=["rojo", "azul"], modo="alguno")
    assert (await evaluar(alguno, "es AZUL", caso(), ctx)).aprobado
    assert not (await evaluar(alguno, "es verde", caso(), ctx)).aprobado
    desde_caso = Contiene(tipo="contiene")
    assert (await evaluar(desde_caso, "son $599", caso(["$599"]), ctx)).aprobado
    assert (await evaluar(desde_caso, "son $599", caso("$599"), ctx)).aprobado
    assert not (await evaluar(desde_caso, "algo", caso(None), ctx)).aprobado


async def test_no_contiene_y_regex() -> None:
    ctx = Contexto()
    nc = NoContiene(tipo="no_contiene", valores=["garantizado"])
    assert not (await evaluar(nc, "Está GARANTIZADO", caso(), ctx)).aprobado
    assert (await evaluar(nc, "Puede ser", caso(), ctx)).aprobado
    rx = Regex(tipo="regex", patron=r"^PED-\d+$")
    assert (await evaluar(rx, "PED-12", caso(), ctx)).aprobado
    assert not (await evaluar(rx, "ped 12", caso(), ctx)).aprobado


async def test_json_valido() -> None:
    r = await evaluar(JsonValido(tipo="json_valido"), "{a: 1}", caso(), Contexto())
    assert not r.aprobado
    assert "JSON inválido" in r.detalle


@pytest.mark.parametrize(
    ("salida", "esperado", "aprobado", "detalle"),
    [
        ('{"categoria": "Facturación"}', {"categoria": "facturacion"}, True, ""),
        ('{"categoria": "envio"}', {"categoria": "facturacion"}, False, "'envio' en vez de"),
        ('{"pedido": null}', {"pedido": None}, True, ""),
        ('{"pedido": "null"}', {"pedido": None}, False, "en vez de null"),
        ("{}", {"categoria": "x"}, False, "falta el campo"),
        ("no es json", {"categoria": "x"}, False, "no es JSON"),
        ('{"ok": true}', {"ok": 1}, False, ""),
        ('{"n": 2}', {"n": 2.0}, True, ""),
    ],
)
async def test_campo_igual(
    salida: str, esperado: dict[str, object], aprobado: bool, detalle: str
) -> None:
    campo = next(iter(esperado))
    r = await evaluar(
        CampoIgual(tipo="campo_igual", campo=campo), salida, caso(esperado), Contexto()
    )
    assert r.aprobado is aprobado
    assert detalle in r.detalle


async def test_campo_que_el_caso_no_define() -> None:
    m = CampoIgual(tipo="campo_igual", campo="categoria")
    r = await evaluar(m, '{"categoria": "x"}', caso({"otro": 1}), Contexto())
    assert r.detalle == "el caso no define esperado.categoria"
    assert not (await evaluar(m, '{"categoria": "x"}', caso("texto"), Contexto())).aprobado


async def test_campo_anidado_y_en_lista() -> None:
    m = CampoIgual(tipo="campo_igual", campo="cliente.pedidos.1")
    salida = json.dumps({"cliente": {"pedidos": ["A", "B"]}})
    assert (
        await evaluar(m, salida, caso({"cliente": {"pedidos": ["A", "B"]}}), Contexto())
    ).aprobado
    fuera = CampoIgual(tipo="campo_igual", campo="cliente.pedidos.5")
    assert not (
        await evaluar(fuera, salida, caso({"cliente": {"pedidos": [0] * 6}}), Contexto())
    ).aprobado


async def test_numero_cercano() -> None:
    m = NumeroCercano(tipo="numero_cercano", campo="total", tolerancia=0.5)
    assert (await evaluar(m, '{"total": "10.3"}', caso({"total": 10}), Contexto())).aprobado
    r = await evaluar(m, '{"total": 12}', caso({"total": 10}), Contexto())
    assert not r.aprobado
    assert "12 en vez de 10 ± 0.5" in r.detalle
    assert not (await evaluar(m, '{"total": "mucho"}', caso({"total": 10}), Contexto())).aprobado
    assert not (await evaluar(m, "texto", caso({"total": 10}), Contexto())).aprobado


async def test_longitud_maxima() -> None:
    m = LongitudMaxima(tipo="longitud_maxima", palabras=3)
    assert (await evaluar(m, "uno dos tres", caso(), Contexto())).aprobado
    r = await evaluar(m, "uno dos tres cuatro", caso(), Contexto())
    assert r.detalle == "4 palabras (máximo 3)"


async def test_juez_aprueba_con_umbral_y_ve_la_referencia() -> None:
    juez = Guionado(lambda s: '{"puntaje": 4, "razon": "Correcta pero escueta."}')
    m = Juez(tipo="juez", rubrica="Es correcta.", umbral=4)
    ctx = Contexto(proveedor=juez, modelo="m", prompt="¿Plazo?")
    r = await evaluar(m, "30 días", caso(["30 días"]), ctx)
    assert r.aprobado
    assert r.puntaje == 0.75
    assert r.detalle == "4/5: Correcta pero escueta."
    enviado: Solicitud = juez.solicitudes[0]
    assert enviado.json
    assert "REFERENCIA" in enviado.prompt
    assert "30 días" in enviado.prompt
    assert "¿Plazo?" in enviado.prompt


async def test_juez_reprueba_y_acota_puntaje() -> None:
    m = Juez(tipo="juez", rubrica="r", umbral=4)
    ctx = Contexto(proveedor=Guionado(lambda s: '{"puntaje": 9}'), modelo="m")
    assert (await evaluar(m, "x", caso(), ctx)).puntaje == 1.0
    ctx = Contexto(proveedor=Guionado(lambda s: '{"puntaje": 2, "razon": "Inventa."}'), modelo="m")
    assert not (await evaluar(m, "x", caso(), ctx)).aprobado


@pytest.mark.parametrize(
    "respuesta", ["no json", '{"razon": "sin puntaje"}', '{"puntaje": "alto"}']
)
async def test_juez_con_veredicto_invalido(respuesta: str) -> None:
    m = Juez(tipo="juez", rubrica="r")
    ctx = Contexto(proveedor=Guionado(lambda s: respuesta), modelo="m")
    r = await evaluar(m, "x", caso(), ctx)
    assert not r.aprobado
    assert "veredicto válido" in r.detalle


async def test_juez_sin_proveedor_y_con_error() -> None:
    m = Juez(tipo="juez", rubrica="r")
    assert "no hay proveedor" in (await evaluar(m, "x", caso(), Contexto())).detalle
    from evalbench.providers.base import ErrorProveedor

    with pytest.raises(ErrorProveedor):
        await evaluar(m, "x", caso(), Contexto(proveedor=SiempreFalla(), modelo="m"))
