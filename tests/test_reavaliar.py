"""Teste do Passo 34: segunda passada — melhores candidatos, contexto de 30 s,
nota final, validação 0-10 e desligar com SEGUNDA_PASSADA = False.
Passo 49: eventos no contexto, `>>` no trecho, campos antigos apagados e
`fora_do_top`. Passo 50: `graca` virou `valor`, `nota_final` ponderada e a
categoria vai na mensagem do usuário."""

import json

import pytest

# Passo 41: no CI só existem pytest e numpy — sem ollama/pydantic o arquivo é
# pulado em vez de falhar.
pytest.importorskip("ollama")
pytest.importorskip("pydantic")

import config
import clipador.reavaliar as reavaliar_mod
from clipador.reavaliar import (
    PROMPT,
    Resposta,
    _contexto,
    _melhores,
    _nota_final,
    _nota_valida,
    executar,
)
from clipador.util import ler_json

TRANSCRICAO = {
    "duracao": 1000.0,
    "segmentos": [
        {"inicio": 0.0, "fim": 10.0, "texto": "fala um"},
        {"inicio": 40.0, "fim": 50.0, "texto": "fala dois"},
        {"inicio": 55.0, "fim": 65.0, "texto": "fala três"},
        {"inicio": 90.0, "fim": 95.0, "texto": "fala quatro"},
        {"inicio": 200.0, "fim": 210.0, "texto": "fala cinco"},
    ],
}

EVENTOS = [
    {"inicio": 42.0, "fim": 46.0, "tipo": "RISADA"},
    {"inicio": 60.0, "fim": 62.0, "tipo": "GRITO"},
]


def _candidato(inicio, fim, nota):
    return {"inicio": inicio, "fim": fim, "nota": nota, "motivo": "qualquer"}


# --- _melhores ---

def test_melhores_pega_os_maires_notas():
    candidatos = [
        _candidato(0.0, 10.0, 6),
        _candidato(20.0, 30.0, 9),
        _candidato(40.0, 50.0, 7),
        _candidato(60.0, 70.0, 10),
    ]
    assert _melhores(candidatos, 2) == [3, 1]  # índices, maior nota primeiro


def test_melhores_empates_mantem_a_ordem():
    candidatos = [
        _candidato(0.0, 10.0, 8),
        _candidato(20.0, 30.0, 8),
        _candidato(40.0, 50.0, 8),
    ]
    assert _melhores(candidatos, 2) == [0, 1]


def test_melhores_top_maior_que_a_lista():
    candidatos = [_candidato(0.0, 10.0, 6), _candidato(20.0, 30.0, 9)]
    assert _melhores(candidatos, 30) == [1, 0]


# --- _contexto ---

def test_contexto_tem_30_antes_e_depois():
    # Trecho 45-55: janela 15 a 85. Entram as falas 40-50, 55-65 e 0-10? Não:
    # 0-10 termina antes de 15. Ficam 40-50 (cruza o começo) e 55-65.
    linhas = _contexto(TRANSCRICAO, None, 45.0, 55.0).splitlines()
    # A fala 40-50 cruza o trecho (45-55) e ganha `>>`; a 55-65 é contexto.
    assert linhas == [">> L1 fala dois", "L2 fala três"]


def test_contexto_comeca_em_zero_quando_trecho_no_inicio():
    # Trecho 0-5: janela 0 a 35; só a fala 0-10 entra.
    linhas = _contexto(TRANSCRICAO, None, 0.0, 5.0).splitlines()
    assert linhas == [">> L1 fala um"]


def test_contexto_para_na_duracao_do_video():
    transcricao = {"duracao": 100.0, "segmentos": [
        {"inicio": 90.0, "fim": 95.0, "texto": "fim"},
        {"inicio": 96.0, "fim": 99.0, "texto": "ultimas"},
    ]}
    # Trecho 85-95: janela 55 a 125, mas o vídeo tem 100 s; só entram falas
    # que cruzam a janela (as duas).
    linhas = _contexto(transcricao, None, 85.0, 95.0).splitlines()
    assert linhas == [">> L1 fim", "L2 ultimas"]


def test_contexto_sem_falas_devolve_vazio():
    transcricao = {"duracao": 1000.0, "segmentos": []}
    assert _contexto(transcricao, None, 100.0, 110.0) == ""


# --- Passo 49: eventos e marcador >> ---

def test_contexto_eventos_em_ordem_de_tempo_com_marcadores():
    # Trecho 45-55: janela 15 a 85. Entram fala 40-50, RISADA 42-46,
    # fala 55-65 e GRITO 60-62, em ordem de tempo. Cruzam o trecho a fala
    # 40-50 e a RISADA 42-46 (marcadas com `>>`); fala 55-65 começa justo em
    # 55 (não cruza) e o GRITO é só contexto.
    linhas = _contexto(TRANSCRICAO, EVENTOS, 45.0, 55.0).splitlines()
    assert linhas == [
        ">> L1 fala dois",
        ">> L2 *RISADA*",
        "L3 fala três",
        "L4 *GRITO*",
    ]


def test_contexto_so_eventos_fora_do_trecho():
    # Trecho 150-160: janela 120 a 190. Nenhuma fala cai nela (a 90-95 acaba
    # antes; a 200-210 começa depois) e nenhum evento também → vazio.
    assert _contexto(TRANSCRICAO, EVENTOS, 150.0, 160.0) == ""


def test_prompt_pede_para_avaliar_so_as_linhas_com_setas():
    assert "Avalie SOMENTE as linhas que começam com >>" in PROMPT
    assert "As outras são contexto." in PROMPT


# --- notas ---

def test_nota_valida_so_entre_0_e_10():
    assert _nota_valida(Resposta(valor=0, faz_sentido=10, preparacao=5))
    assert not _nota_valida(Resposta(valor=-1, faz_sentido=5, preparacao=5))
    assert not _nota_valida(Resposta(valor=5, faz_sentido=11, preparacao=5))


def test_nota_final_ponderada_com_uma_casa():
    # Passo 50: 0.6*valor + 0.2*faz_sentido + 0.2*preparacao.
    assert _nota_final(Resposta(valor=8, faz_sentido=7, preparacao=6)) == 7.4
    assert _nota_final(Resposta(valor=9, faz_sentido=8, preparacao=7)) == 8.4
    assert _nota_final(Resposta(valor=10, faz_sentido=9, preparacao=8)) == 9.4
    # Teste do spec: valor 2, sentido 9, preparação 9 dá 4.8.
    assert _nota_final(Resposta(valor=2, faz_sentido=9, preparacao=9)) == 4.8


# --- executar ---

def test_executar_desligado_nao_mexa_nem_escreve(tmp_path):
    config.SEGUNDA_PASSADA = False
    try:
        transcricao = tmp_path / "transcricao.json"
        candidatos = tmp_path / "candidatos.json"
        transcricao.write_text(json.dumps(TRANSCRICAO), encoding="utf-8")
        candidatos.write_text(json.dumps([_candidato(40.0, 50.0, 8)]),
                              encoding="utf-8")
        executar(tmp_path / "video.mp4", tmp_path)
        # Nada foi gravado: o candidato continua sem nota_final.
        assert "nota_final" not in ler_json(candidatos)[0]
    finally:
        config.SEGUNDA_PASSADA = True


def _fake_ollama(monkeypatch):
    """Passo 49: simula uma resposta válida da IA sem tocar o Ollama."""
    class Mensagem:
        content = '{"valor": 8, "faz_sentido": 7, "preparacao": 6}'

    class RespostaChat:
        message = Mensagem()

    monkeypatch.setattr(reavaliar_mod.ollama, "chat",
                        lambda **kwargs: RespostaChat())
    monkeypatch.setattr(reavaliar_mod.ollama, "generate", lambda **kwargs: None)


def test_executar_apaga_campos_antigos_e_marca_fora_do_top(tmp_path, monkeypatch):
    # Passo 62: a segunda passada avalia 2 * limite_de_cortes(duracao). Com o
    # limite simulado em 1, os 2 candidatos de maior `nota` são reavaliados; o
    # de menor nota sai com `fora_do_top` e perde as notas velhas.
    from clipador import selecionar as selecionar_mod
    _fake_ollama(monkeypatch)
    monkeypatch.setattr(selecionar_mod, "limite_de_cortes", lambda duracao: 1)
    (tmp_path / "transcricao.json").write_text(json.dumps(TRANSCRICAO),
                                               encoding="utf-8")
    candidatos = tmp_path / "candidatos.json"
    candidatos.write_text(json.dumps([
        {"inicio": 40.0, "fim": 50.0, "nota": 9, "motivo": "a"},
        {"inicio": 100.0, "fim": 110.0, "nota": 8, "motivo": "c",
         "nota_final": 9.9, "nota_graca": 10, "nota_valor": 10,
         "fora_do_top": False},
        {"inicio": 200.0, "fim": 210.0, "nota": 3, "motivo": "b",
         "nota_final": 9.9, "nota_graca": 10, "nota_valor": 10,
         "fora_do_top": False},
    ]), encoding="utf-8")

    executar(tmp_path / "video.mp4", tmp_path)

    salvos = ler_json(candidatos)
    # Os dois melhores foram reavaliados: 0.6*8 + 0.2*7 + 0.2*6 = 7.4 (Passo 50).
    assert salvos[0]["nota_final"] == 7.4
    assert salvos[0]["fora_do_top"] is False
    assert salvos[0]["nota_valor"] == 8
    assert salvos[1]["nota_final"] == 7.4
    assert salvos[1]["fora_do_top"] is False
    # O de menor nota ficou fora e as notas de uma execução anterior sumiram.
    assert salvos[2]["fora_do_top"] is True
    assert "nota_final" not in salvos[2]
    assert "nota_graca" not in salvos[2]
    assert "nota_valor" not in salvos[2]


def test_executar_usa_eventos_no_contexto(tmp_path, monkeypatch):
    # Passo 49: com eventos.json presente, o contexto enviado à IA inclui
    # *RISADA*/*GRITO* e marca o trecho com `>>`.
    vistos = []

    class Mensagem:
        content = '{"valor": 8, "faz_sentido": 7, "preparacao": 6}'

    class RespostaChat:
        message = Mensagem()

    def chat_falso(**kwargs):
        vistos.append(kwargs["messages"][1]["content"])
        return RespostaChat()

    monkeypatch.setattr(reavaliar_mod.ollama, "chat", chat_falso)
    monkeypatch.setattr(reavaliar_mod.ollama, "generate", lambda **kwargs: None)

    (tmp_path / "transcricao.json").write_text(json.dumps(TRANSCRICAO),
                                               encoding="utf-8")
    (tmp_path / "eventos.json").write_text(json.dumps(EVENTOS), encoding="utf-8")
    (tmp_path / "candidatos.json").write_text(
        json.dumps([{"inicio": 40.0, "fim": 50.0, "nota": 9, "motivo": "a"}]),
        encoding="utf-8")

    executar(tmp_path / "video.mp4", tmp_path)

    # Passo 50: a mensagem da IA começa com a categoria do trecho (o candidato
    # não tem `categoria`, então vale o padrão "engracado").
    assert vistos == ["Categoria do trecho: engracado\n\n" + "\n".join([
        ">> L1 fala dois",
        ">> L2 *RISADA*",
        "L3 fala três",
        "L4 *GRITO*",
    ])]
