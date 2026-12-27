"""Testes dos Passos 5, 18 e 23: folga, repetição, nota baixa, limites e bônus de risada."""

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


# --- Passo 23: bônus de RISADA ---

RISADA = [{"inicio": 105.0, "fim": 107.0, "tipo": "RISADA"}]
GRITO = [{"inicio": 105.0, "fim": 106.0, "tipo": "GRITO"}]


def test_risada_passa_filtro_da_nota_minima():
    # Nota 5 abaixo do mínimo (6), mas com RISADA dentro da janela passa.
    candidatos = [{"inicio": 100.0, "fim": 110.0, "nota": 5, "motivo": "meio termo"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0, RISADA)
    assert len(cortes) == 1
    # O campo `nota` salvo continua o da IA.
    assert cortes[0]["nota"] == 5


def test_grito_sozinho_nao_da_bonus():
    candidatos = [{"inicio": 100.0, "fim": 110.0, "nota": 5, "motivo": "meio termo"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0, GRITO)
    assert cortes == []


def test_risada_fora_da_janela_nao_da_bonus():
    # RISADA em 130.0 está além de fim + 3 (110 + 3 = 113).
    risada_longe = [{"inicio": 130.0, "fim": 132.0, "tipo": "RISADA"}]
    candidatos = [{"inicio": 100.0, "fim": 110.0, "nota": 5, "motivo": "meio termo"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0, risada_longe)
    assert cortes == []


def test_risada_antes_do_inicio_nao_da_bonus():
    risada_antes = [{"inicio": 90.0, "fim": 92.0, "tipo": "RISADA"}]
    candidatos = [{"inicio": 100.0, "fim": 110.0, "nota": 5, "motivo": "meio termo"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0, risada_antes)
    assert cortes == []


def test_sem_eventos_muda_nada():
    candidatos = [{"inicio": 100.0, "fim": 110.0, "nota": 5, "motivo": "meio termo"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0, None)
    assert cortes == []


def test_risada_ordena_acima_de_nota_maior():
    # Dois candidatos que se sobrepõem: nota 9 sem risada vs nota 8 com risada.
    # Com o bônus (8 + 1.0 = 9.0 > ... empate?) — bônus 1.0 dá 9.0, e o sort é
    # estável, então o da lista com bônus precisa vir primeiro em empate... Para
    # evitar empate, usa nota 8.5 + 1.0 = 9.5 > 9.
    candidatos = [
        {"inicio": 100.0, "fim": 110.0, "nota": 9.0, "motivo": "sem risada"},
        {"inicio": 102.0, "fim": 112.0, "nota": 8.5, "motivo": "com risada"},
    ]
    # Risada em 114.0: dentro da janela do segundo (102 a 112+3=115),
    # fora da do primeiro (100 a 110+3=113).
    risada_tarde = [{"inicio": 114.0, "fim": 116.0, "tipo": "RISADA"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0, risada_tarde)
    assert len(cortes) == 1
    # O da nota efetiva maior (8.5 + bônus = 9.5) é aceito primeiro.
    assert cortes[0]["motivo"] == "com risada"
    assert cortes[0]["nota"] == 8.5