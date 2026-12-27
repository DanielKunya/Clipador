"""Teste do Passo 34: segunda passada — melhores candidatos, contexto de 30 s,
nota final (média), validação 0-10 e desligar com SEGUNDA_PASSADA = False."""

import json

import pytest

# Passo 41: no CI só existem pytest e numpy — sem ollama/pydantic o arquivo é
# pulado em vez de falhar.
pytest.importorskip("ollama")
pytest.importorskip("pydantic")

import config
from clipador.reavaliar import (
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
    linhas = _contexto(TRANSCRICAO, 45.0, 55.0).splitlines()
    assert linhas == ["L1 fala dois", "L2 fala três"]


def test_contexto_comeca_em_zero_quando_trecho_no_inicio():
    # Trecho 0-5: janela 0 a 35; só a fala 0-10 entra.
    linhas = _contexto(TRANSCRICAO, 0.0, 5.0).splitlines()
    assert linhas == ["L1 fala um"]


def test_contexto_para_na_duracao_do_video():
    transcricao = {"duracao": 100.0, "segmentos": [
        {"inicio": 90.0, "fim": 95.0, "texto": "fim"},
        {"inicio": 96.0, "fim": 99.0, "texto": "ultimas"},
    ]}
    # Trecho 85-95: janela 55 a 125, mas o vídeo tem 100 s; só entram falas
    # que cruzam a janela (as duas).
    linhas = _contexto(transcricao, 85.0, 95.0).splitlines()
    assert linhas == ["L1 fim", "L2 ultimas"]


def test_contexto_sem_falas_devolve_vazio():
    transcricao = {"duracao": 1000.0, "segmentos": []}
    assert _contexto(transcricao, 100.0, 110.0) == ""


# --- notas ---

def test_nota_valida_so_entre_0_e_10():
    assert _nota_valida(Resposta(graca=0, faz_sentido=10, preparacao=5))
    assert not _nota_valida(Resposta(graca=-1, faz_sentido=5, preparacao=5))
    assert not _nota_valida(Resposta(graca=5, faz_sentido=11, preparacao=5))


def test_nota_final_e_a_media_com_uma_casa():
    assert _nota_final(Resposta(graca=8, faz_sentido=7, preparacao=6)) == 7.0
    assert _nota_final(Resposta(graca=9, faz_sentido=8, preparacao=7)) == 8.0
    assert _nota_final(Resposta(graca=10, faz_sentido=9, preparacao=8)) == 9.0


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
