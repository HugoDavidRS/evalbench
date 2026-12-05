import asyncio

import pytest

from evalbench.metricas import ResultadoMetrica
from evalbench.providers.base import ErrorProveedor, ErrorReintentable, Generacion, Solicitud
from evalbench.runner import ConReintentos, Corrida, ResultadoCaso, Ritmo, ejecutar
from tests.conftest import Guionado, SiempreFalla, responder_bien


async def test_corrida_perfecta(mini) -> None:  # type: ignore[no-untyped-def]
    prov = Guionado(responder_bien)
    vistos: list[str] = []
    c = await ejecutar(mini, "v1", prov, al_terminar_caso=lambda r: vistos.append(r.caso_id))
    assert (c.total, c.aprobados, c.tasa_aprobacion, c.puntaje_medio) == (3, 3, 1.0, 1.0)
    assert sorted(vistos) == ["a", "b", "c"]
    assert [r.caso_id for r in c.resultados] == ["a", "b", "c"]  # conserva el orden de la suite
    s = prov.solicitudes[0]
    assert (s.modelo, s.json, s.temperatura) == ("modelo-prueba", True, 0.0)
    assert c.tokens_entrada == 30
    assert c.tokens_salida == 15
    assert c.por_metrica() == {"json_valido": 1.0, "campo_igual:color": 1.0}


async def test_modelo_y_casos_explicitos(mini) -> None:  # type: ignore[no-untyped-def]
    prov = Guionado(lambda s: '{"color": "azul"}')
    c = await ejecutar(mini, "v2", prov, modelo="otro", casos=mini.casos[:2], etiqueta="abc")
    assert c.modelo == "otro"
    assert c.etiqueta == "abc"
    assert [r.aprobado for r in c.resultados] == [True, False]
    assert c.resultados[1].puntaje == 0.5


async def test_error_del_proveedor_queda_en_el_caso(mini) -> None:  # type: ignore[no-untyped-def]
    c = await ejecutar(mini, "v1", SiempreFalla())
    assert c.errores == 3
    assert c.tasa_aprobacion == 0
    assert c.resultados[0].error == "clave inválida"
    assert c.latencia(50) == 0.0


async def test_respeta_la_concurrencia(mini) -> None:  # type: ignore[no-untyped-def]
    activos = 0
    maximo = 0

    class Lento:
        async def generar(self, s: Solicitud) -> Generacion:
            nonlocal activos, maximo
            activos += 1
            maximo = max(maximo, activos)
            await asyncio.sleep(0.01)
            activos -= 1
            return Generacion("{}")

    await ejecutar(mini, "v1", Lento(), concurrencia=2)
    assert maximo == 2


def test_percentiles_y_corrida_vacia() -> None:
    res = [
        ResultadoCaso(str(i), "", [ResultadoMetrica("m", 1, True)], latencia_ms=float(i))
        for i in range(1, 101)
    ]
    c = Corrida("s", "v1", "m", res)
    assert c.latencia(50) == 51.0
    assert c.latencia(95) == 95.0
    vacia = Corrida("s", "v1", "m", [])
    assert (vacia.tasa_aprobacion, vacia.puntaje_medio) == (0.0, 0.0)
    assert ResultadoCaso("x", "", []).puntaje == 0.0


class FallaNVeces:
    def __init__(self, n: int, espera: float | None = None) -> None:
        self.n = n
        self.espera = espera
        self.llamadas = 0

    async def generar(self, s: Solicitud) -> Generacion:
        self.llamadas += 1
        if self.llamadas <= self.n:
            raise ErrorReintentable("429", self.espera)
        return Generacion("ok")


async def test_reintenta_con_espera_exponencial() -> None:
    esperas: list[float] = []

    async def dormir(t: float) -> None:
        esperas.append(t)

    p = ConReintentos(FallaNVeces(3), dormir=dormir, espera_base=1)
    assert (await p.generar(Solicitud("m", "x"))).texto == "ok"
    assert p.reintentos == 3
    assert 1 <= esperas[0] <= 1.25
    assert 2 <= esperas[1] <= 2.5
    assert 4 <= esperas[2] <= 5


async def test_usa_la_espera_que_sugiere_la_api() -> None:
    esperas: list[float] = []

    async def dormir(t: float) -> None:
        esperas.append(t)

    p = ConReintentos(FallaNVeces(1, espera=20), dormir=dormir)
    await p.generar(Solicitud("m", "x"))
    assert 20 <= esperas[0] <= 25


async def test_se_rinde_tras_el_ultimo_intento() -> None:
    async def dormir(t: float) -> None:
        return None

    p = ConReintentos(FallaNVeces(10), intentos=3, dormir=dormir)
    with pytest.raises(ErrorReintentable):
        await p.generar(Solicitud("m", "x"))


async def test_errores_definitivos_no_se_reintentan() -> None:
    p = ConReintentos(SiempreFalla())
    with pytest.raises(ErrorProveedor):
        await p.generar(Solicitud("m", "x"))
    assert p.reintentos == 0


async def test_ritmo_reparte_las_solicitudes(monkeypatch: pytest.MonkeyPatch) -> None:
    dormidas: list[float] = []

    async def dormir(t: float) -> None:
        dormidas.append(round(t, 3))

    monkeypatch.setattr(asyncio, "sleep", dormir)
    ritmo = Ritmo(60, reloj=lambda: 100.0)  # una por segundo, el reloj no avanza
    for _ in range(3):
        await ritmo.esperar()
    assert dormidas == [1.0, 2.0]
    await Ritmo(0).esperar()  # sin límite no espera
