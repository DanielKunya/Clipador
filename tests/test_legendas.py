"""Passo 36: agrupamento por pausa e destaque palavra a palavra nas legendas."""

import pytest

pysubs2 = pytest.importorskip("pysubs2")

from clipador.legendas import COR_AMARELO, _agrupar, _criar_ass  # noqa: E402


def _palavras():
    """Cinco palavras seguidas, sem pausa grande entre elas."""
    return [
        (0.0, 0.5, "um"),
        (0.6, 1.0, "dois"),
        (1.1, 1.5, "tres"),
        (1.6, 2.0, "quatro"),
        (2.1, 2.5, "cinco"),
    ]


def test_agrupa_no_maximo_quatro_palavras():
    grupos = _agrupar(_palavras())
    assert [[p[2] for p in g] for g in grupos] == [
        ["um", "dois", "tres", "quatro"], ["cinco"]]


def test_novo_grupo_quando_a_pausa_passa_o_limite():
    palavras = [
        (0.0, 0.5, "um"),
        (0.6, 1.0, "dois"),
        # 1.0s de pausa depois de "dois" — passa de PAUSA_LEGENDA (0.8).
        (2.0, 2.5, "tres"),
        (2.6, 3.0, "quatro"),
    ]
    grupos = _agrupar(palavras)
    assert [[p[2] for p in g] for g in grupos] == [
        ["um", "dois"], ["tres", "quatro"]]


def test_destaque_um_evento_por_palavra_com_a_atual_em_amarelo(tmp_path):
    palavras = _palavras()[:3]
    transcricao = {"segmentos": [{
        "texto": "um dois tres",
        "palavras": [{"inicio": p[0], "fim": p[1], "palavra": " " + p[2]}
                     for p in palavras],
    }]}
    corte = {"inicio": 0.0, "fim": 5.0}
    caminho = _criar_ass(transcricao, corte, tmp_path)
    subs = pysubs2.SSAFile.load(str(caminho))
    # Um evento por palavra, não um por grupo.
    assert len(subs.events) == 3
    for j, evento in enumerate(subs.events):
        # A palavra atual aparece dentro do destaque amarelo.
        assert COR_AMARELO + palavras[j][2] in evento.text


def test_destaque_so_pinta_a_palavra_atual(tmp_path):
    transcricao = {"segmentos": [{
        "texto": "um dois",
        "palavras": [{"inicio": 0.0, "fim": 0.5, "palavra": " um"},
                     {"inicio": 0.6, "fim": 1.0, "palavra": " dois"}],
    }]}
    corte = {"inicio": 0.0, "fim": 5.0}
    caminho = _criar_ass(transcricao, corte, tmp_path)
    subs = pysubs2.SSAFile.load(str(caminho))
    # No evento de "um", só "um" está em amarelo; "dois" fica branco.
    texto = subs.events[0].text
    assert COR_AMARELO + "um" in texto
    assert COR_AMARELO + "dois" not in texto
    # O segundo evento começa quando "dois" é falado.
    assert subs.events[1].start == 600