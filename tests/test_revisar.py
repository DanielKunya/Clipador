"""Passo 36: correção do texto das falas na tela de revisão."""

import pytest

pytest.importorskip("gradio")

from clipador.revisar import (  # noqa: E402
    _parsear_linha,
    _redistribuir_palavras,
    _segmentos_do_corte,
)


def test_parsear_linha():
    assert _parsear_linha("[1.5s -> 3.0s] ola tudo bem") == (1.5, 3.0, "ola tudo bem")
    assert _parsear_linha("linha quebrada") is None


def test_segmentos_do_corte_filtra_pelos_tempos():
    transcricao = {"segmentos": [
        {"inicio": 0.0, "fim": 2.0, "texto": "a"},
        {"inicio": 2.0, "fim": 4.0, "texto": "b"},
        {"inicio": 4.0, "fim": 6.0, "texto": "c"},
    ]}
    corte = {"inicio": 1.0, "fim": 5.0}
    assert [s["texto"] for s in _segmentos_do_corte(corte, transcricao)] == ["a", "b", "c"]


def test_redistribuir_palavras_proporcional_ao_tamanho():
    seg = {"inicio": 0.0, "fim": 3.0, "texto": "aa b",
           "palavras": [{"inicio": 0.0, "fim": 1.0, "palavra": " aa"},
                        {"inicio": 1.0, "fim": 2.0, "palavra": " b"}]}
    _redistribuir_palavras(seg)
    palavras = seg["palavras"]
    assert [p["palavra"] for p in palavras] == [" aa", " b"]
    # "aa" tem peso 3 e "b" peso 2 -> 1.8s e 1.2s de duracao.
    assert abs(palavras[0]["fim"] - 1.8) < 0.01
    assert abs(palavras[1]["fim"] - 3.0) < 0.01


def test_redistribuir_palavras_sem_texto_limpa_a_lista():
    seg = {"inicio": 0.0, "fim": 2.0, "texto": "   ", "palavras": [{"x": 1}]}
    _redistribuir_palavras(seg)
    assert seg["palavras"] == []