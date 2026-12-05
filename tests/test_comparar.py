import pytest

from evalbench.comparar import bootstrap_pareado, comparar, mcnemar_exacto
from evalbench.metricas import ResultadoMetrica
from evalbench.reporte import comparacion_md, corrida_md
from evalbench.runner import Corrida, ResultadoCaso


def corrida(
    prompt: str, aprobados: list[bool], suite: str = "s", ids: list[str] | None = None
) -> Corrida:
    ids = ids or [f"c{i:02d}" for i in range(len(aprobados))]
    res = [
        ResultadoCaso(cid, "{}", [ResultadoMetrica("m", float(ok), ok, "" if ok else "mal")], 100.0)
        for cid, ok in zip(ids, aprobados, strict=True)
    ]
    return Corrida(suite, prompt, "modelo", res)


@pytest.mark.parametrize(
    ("b", "c", "p"),
    [
        (0, 0, 1.0),
        (0, 6, 0.03125),
        (6, 0, 0.03125),
        (1, 9, 0.021484375),
        (3, 3, 1.0),
        (2, 5, 0.453125),
    ],
)
def test_mcnemar_exacto(b: int, c: int, p: float) -> None:
    assert mcnemar_exacto(b, c) == pytest.approx(p)


def test_bootstrap_es_determinista_y_contiene_la_media() -> None:
    dif = [0.0] * 20 + [1.0] * 10
    lo, hi = bootstrap_pareado(dif)
    assert lo < 1 / 3 < hi
    assert (lo, hi) == bootstrap_pareado(dif)
    assert bootstrap_pareado([]) == (0.0, 0.0)


def test_mejora_significativa() -> None:
    base = corrida("v1", [False] * 8 + [True] * 12)
    nueva = corrida("v2", [True] * 20)
    cmp = comparar(base, nueva)
    assert cmp.veredicto == "mejora"
    assert len(cmp.arreglos) == 8
    assert cmp.regresiones == []
    assert cmp.diferencia_tasa == pytest.approx(0.4)
    assert cmp.intervalo_puntaje[0] > 0


def test_una_caida_pequena_pero_mayor_a_la_tolerancia_es_regresion() -> None:
    base = corrida("v1", [True] * 20)
    nueva = corrida("v2", [False] + [True] * 19)
    cmp = comparar(base, nueva, max_caida=0.02)
    assert cmp.p_mcnemar == 1.0
    assert cmp.veredicto == "regresion"
    assert comparar(base, nueva, max_caida=0.10).veredicto == "sin_cambio"


def test_cambios_que_se_compensan() -> None:
    base = corrida("v1", [True, False] * 10)
    nueva = corrida("v2", [False, True] * 10)
    cmp = comparar(base, nueva)
    assert cmp.veredicto == "sin_cambio"
    assert len(cmp.regresiones) == len(cmp.arreglos) == 10


def test_casos_sin_pareja_y_suites_distintas() -> None:
    base = corrida("v1", [True, True], ids=["a", "b"])
    nueva = corrida("v2", [True, True], ids=["b", "c"])
    cmp = comparar(base, nueva)
    assert (cmp.casos_comunes, cmp.solo_en_base, cmp.solo_en_nueva) == (1, ["a"], ["c"])
    with pytest.raises(ValueError, match="suites distintas"):
        comparar(base, corrida("v2", [True], suite="otra"))


def test_reportes_markdown() -> None:
    base = corrida("v1", [False] * 8 + [True] * 12)
    nueva = corrida("v2", [True] * 19 + [False])
    md = comparacion_md(comparar(base, nueva))
    assert md.startswith("## Mejora: `v1` → `v2` en s")
    assert "**Arreglados:** `c00`" in md
    assert "**Regresiones:** `c19`" in md
    texto = corrida_md(nueva)
    assert "| 20 | 19 | 95.0 % |" in texto
    assert "| `c19` | m: mal |" in texto
    otra = Corrida("s", "v2", "m", [*base.resultados[:1], ResultadoCaso("z", "", [], error="a|b")])
    assert "| `z` | a/b |" in corrida_md(otra)
    assert "Casos sin pareja" in comparacion_md(comparar(otra, corrida("v3", [True], ids=["q"])))
