"""Testes dos Passos 5, 18, 23, 31 e 34: folga, repetição, nota baixa, limites,
bônus de risada, cortes em pausas, cauda depois da RISADA e nota_final."""

import config
from clipador.selecionar import (
    _extender_risada,
    _pausa_mais_proxima,
    limite_de_cortes,
    selecionar,
)

TRANSCRICAO = {
    "duracao": 1000.0,
    "segmentos": [
        {"inicio": 10.0, "fim": 20.0, "texto": "falha um"},
        {"inicio": 100.0, "fim": 120.0, "texto": "falha dois"},
        {"inicio": 300.0, "fim": 320.0, "texto": "falha três"},
    ],
}


def test_limite_de_cortes_proporcional_a_duracao():
    # Passo 62: 30 min dá 15 (piso), 2 h dá 20 e 6 h dá 60 (10 por hora).
    assert limite_de_cortes(30 * 60) == 15
    assert limite_de_cortes(2 * 3600) == 20
    assert limite_de_cortes(6 * 3600) == 60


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


# --- Passo 31: pausas entre palavras e cauda da RISADA ---

# Pausas: 20->21 (meio 20.5, tem 1 s) e 30->60 (meio 45, tem 30 s).
TRANSCRICAO_PAUSA = {
    "duracao": 1000.0,
    "segmentos": [
        {"inicio": 10.0, "fim": 20.0, "texto": "fala um"},
        {"inicio": 21.0, "fim": 30.0, "texto": "fala dois"},
        {"inicio": 60.0, "fim": 70.0, "texto": "fala três"},
    ],
}


def test_pausa_mais_proxima_encontra_o_meio_do_intervalo():
    segmentos = TRANSCRICAO_PAUSA["segmentos"]
    assert _pausa_mais_proxima(21.0, segmentos) == 20.5
    assert _pausa_mais_proxima(44.0, segmentos) == 45.0


def test_pausa_longe_devolve_none():
    segmentos = TRANSCRICAO_PAUSA["segmentos"]
    # 95 está a mais de 3 s das pausas (meios 20.5 e 45).
    assert _pausa_mais_proxima(95.0, segmentos) is None


def test_pausa_menor_que_pausa_minima_nao_conta():
    segmentos = [
        {"inicio": 0.0, "fim": 10.0, "texto": "a"},
        {"inicio": 10.2, "fim": 20.0, "texto": "b"},  # pausa de 0.2 s < 0.4
    ]
    assert _pausa_mais_proxima(10.1, segmentos) is None


def test_inicio_do_corte_vira_pausa():
    # Candidato 26-28: com folga vira 21-31; 21 está a 0.5 s da pausa 20.5.
    candidatos = [{"inicio": 26.0, "fim": 28.0, "nota": 9, "motivo": "perto da pausa"}]
    cortes = selecionar(candidatos, TRANSCRICAO_PAUSA, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["inicio"] == 20.5


def test_risada_que_atravessa_o_fim_estende_o_corte():
    # Candidato 14-18 com folga vira 9-21; RISADA 20.5-23 atravessa o fim.
    candidatos = [{"inicio": 14.0, "fim": 18.0, "nota": 9, "motivo": "risada no fim"}]
    risada = [{"inicio": 20.5, "fim": 23.0, "tipo": "RISADA"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0, risada)
    assert len(cortes) == 1
    # Estende até 23 + RISADA_DEPOIS (1.0) = 24.
    assert cortes[0]["fim"] == 24.0
    assert cortes[0]["inicio"] == 9.0


def test_extensao_da_risada_respeita_corte_maximo():
    candidatos = [{"inicio": 10.0, "fim": 80.0, "nota": 9, "motivo": "longo"}]
    risada = [{"inicio": 82.0, "fim": 86.0, "tipo": "RISADA"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0, risada)
    assert len(cortes) == 1
    # fim 83 + cauda = 87; duração 82 > CORTE_MAXIMO, encurta pelo início.
    assert cortes[0]["fim"] == 87.0
    assert cortes[0]["fim"] - cortes[0]["inicio"] == config.CORTE_MAXIMO


def test_extensao_da_risada_nao_passa_da_duracao():
    transcricao = {"duracao": 100.0, "segmentos": [{"inicio": 10.0, "fim": 20.0,
                                                    "texto": "a"}]}
    candidatos = [{"inicio": 88.0, "fim": 94.0, "nota": 9, "motivo": "quase o fim"}]
    risada = [{"inicio": 96.0, "fim": 101.0, "tipo": "RISADA"}]
    cortes = selecionar(candidatos, transcricao, 100.0, risada)
    assert len(cortes) == 1
    # 101 + 1.0 = 102, aparado na duração do vídeo.
    assert cortes[0]["fim"] == 100.0


def test_extender_risada_sozinha():
    assert _extender_risada(50.0, None, 1000.0) == 50.0
    assert _extender_risada(50.0, [], 1000.0) == 50.0
    # GRITO atravessando não estende (só RISADA).
    grito = [{"inicio": 49.0, "fim": 52.0, "tipo": "GRITO"}]
    assert _extender_risada(50.0, grito, 1000.0) == 50.0
    # RISADA totalmente antes do fim não estende.
    risada_antes = [{"inicio": 40.0, "fim": 45.0, "tipo": "RISADA"}]
    assert _extender_risada(50.0, risada_antes, 1000.0) == 50.0
    risada = [{"inicio": 49.0, "fim": 52.0, "tipo": "RISADA"}]
    assert _extender_risada(50.0, risada, 1000.0) == 53.0


# --- Passo 34: nota_final da segunda passada ---

def test_nota_final_baixa_remove_o_candidato():
    # nota 9 mas nota_final 4 (abaixo do mínimo 6): removido.
    candidatos = [{"inicio": 100.0, "fim": 110.0, "nota": 9, "motivo": "reprovado",
                   "nota_final": 4.0}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert cortes == []


def test_nota_final_alta_passa_com_nota_baixa():
    # nota 3 (abaixo do mínimo) mas nota_final 8: passa. O campo `nota`
    # salvo continua o da primeira passada.
    candidatos = [{"inicio": 100.0, "fim": 110.0, "nota": 3, "motivo": "recuperado",
                   "nota_final": 8.0}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["nota"] == 3


def test_nota_final_ordena_a_escolha():
    # Dois candidatos sobrepostos: nota 9 sem nota_final vs nota_final 9.5.
    # O da nota efetiva maior é aceito primeiro.
    candidatos = [
        {"inicio": 100.0, "fim": 110.0, "nota": 9, "motivo": "sem reavaliar"},
        {"inicio": 102.0, "fim": 112.0, "nota": 7, "motivo": "reavaliado",
         "nota_final": 9.5},
    ]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["motivo"] == "reavaliado"
    # O `nota` salvo é o da primeira passada, não a nota_final.
    assert cortes[0]["nota"] == 7


def test_sem_nota_final_usa_a_nota_normal():
    candidatos = [{"inicio": 300.0, "fim": 315.0, "nota": 8, "motivo": "sem reavaliar"}]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1


def test_empate_de_nota_final_desempata_pela_nota():
    # Segunda passada dá nota_final igual aos dois candidatos: vence quem tem
    # `nota` maior na primeira passada; o outro cai por sobreposição.
    candidatos = [
        {"inicio": 100.0, "fim": 110.0, "nota": 8, "motivo": "primeira menor",
         "nota_final": 7.0},
        {"inicio": 102.0, "fim": 112.0, "nota": 10, "motivo": "primeira maior",
         "nota_final": 7.0},
    ]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["motivo"] == "primeira maior"
    assert cortes[0]["nota"] == 10


# --- Passo 49: fora_do_top ---

def test_fora_do_top_e_ignorado_com_segunda_passada_ligada(monkeypatch):
    # Nota alta mas fora do top: não entra quando SEGUNDA_PASSADA é True.
    monkeypatch.setattr(config, "SEGUNDA_PASSADA", True)
    candidatos = [
        {"inicio": 10.0, "fim": 20.0, "nota": 9, "motivo": "fora",
         "fora_do_top": True},
        {"inicio": 100.0, "fim": 110.0, "nota": 9, "motivo": "dentro"},
    ]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["motivo"] == "dentro"


def test_fora_do_top_nao_exclui_com_segunda_passada_desligada(monkeypatch):
    # Flag antiga de outra execução não pode excluir ninguém quando a segunda
    # passada está desligada.
    monkeypatch.setattr(config, "SEGUNDA_PASSADA", False)
    candidatos = [
        {"inicio": 10.0, "fim": 20.0, "nota": 9, "motivo": "flag velha",
         "fora_do_top": True},
    ]
    cortes = selecionar(candidatos, TRANSCRICAO, 1000.0)
    assert len(cortes) == 1
    assert cortes[0]["motivo"] == "flag velha"