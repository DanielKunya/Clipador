"""Testes dos Passos 5 e 18: folga, repetição, nota baixa e limites."""

import config
from clipador.selecionar import selecionar

TRANSCRICAO = {
    "duracao": 1000.0,
    "segmentos": [
        {"inicio": 10.0, "fim": 20.0, "texto": "falha um"},
        {"inicio": 100.0, "fim": 120.0, "texto": "falha dois"},
        {"inicio": 300.0, "fim": 320.0, "texto": "falha três"},
    ],
}


def test_folga_nao_fica_negativa():
    candidatos = [{"inicio": 2.0, "fim": 30.0, "nota": 9, "motivo": "começo do vídeo"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["inicio"] >= 0.0


def test_repetido_e_removido():
    candidatos = [
        {"inicio": 100.0, "fim": 110.0, "nota": 9, "motivo": "um"},
        {"inicio": 102.0, "fim": 112.0, "nota": 8, "motivo": "dois, quase igual"},
    ]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["nota"] == 9


def test_nota_baixa_e_removida():
    candidatos = [{"inicio": 300.0, "fim": 315.0, "nota": 3, "motivo": "sem graça"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert cortes == []


def test_corte_longo_e_limitado():
    candidatos = [{"inicio": 100.0, "fim": 300.0, "nota": 9, "motivo": "corte bem longo"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    # Passo 18: encurta pelo início e preserva o desfecho (fim).
    assert cortes[0]["fim"] - cortes[0]["inicio"] == config.CORTE_MAXIMO
    assert cortes[0]["inicio"] >= 0.0


def test_candidato_alem_do_fim_do_video():
    # Passo 18: dentro do vídeo é aparado; totalmente além do fim é removido.
    candidatos = [
        {"inicio": 990.0, "fim": 1200.0, "nota": 9, "motivo": "passa do fim"},
        {"inicio": 1050.0, "fim": 1100.0, "nota": 9, "motivo": "começa depois do fim"},
    ]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["inicio"] >= 0.0
    assert cortes[0]["fim"] <= 1000.0


def test_lista_original_nao_muda():
    candidatos = [{"inicio": 100.0, "fim": 110.0, "nota": 9, "motivo": "um"}]
    antes = [dict(c) for c in candidatos]
    selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert candidatos == antes