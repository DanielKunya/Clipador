"""Testes do Passo 30: linhas numeradas (L1, L2, ...) em notas.py, a IA devolve
linha_inicio/linha_fim e o Python converte para segundos; candidatos.json não
muda de formato. Passo 35: segmentos que cruzam a borda do bloco entram e a
validação usa os limites das linhas enviadas."""

import pytest

# Passo 41: no CI só existem pytest e numpy — sem ollama/pydantic o arquivo é
# pulado em vez de falhar.
pytest.importorskip("ollama")
pytest.importorskip("pydantic")

from clipador.notas import (
    Trecho,
    _converter_linhas,
    _exemplos_humor,
    _linhas_do_bloco,
    _validar,
)


def _transcricao():
    return {
        "duracao": 30.0,
        "segmentos": [
            {"inicio": 0.0, "fim": 5.0, "texto": "oi gente"},
            {"inicio": 5.0, "fim": 10.0, "texto": "tudo bem?"},
            {"inicio": 20.0, "fim": 25.0, "texto": "caiu de novo"},
        ],
    }


def _eventos():
    return [
        {"inicio": 10.0, "fim": 11.0, "tipo": "RISADA"},
        {"inicio": 25.0, "fim": 26.0, "tipo": "GRITO"},
    ]


def test_linhas_sao_numeradas_na_ordem_de_tempo():
    linhas, times = _linhas_do_bloco(_transcricao(), _eventos(), 0.0, 30.0)
    assert linhas == [
        "L1 oi gente",
        "L2 tudo bem?",
        "L3 *RISADA*",
        "L4 caiu de novo",
        "L5 *GRITO*",
    ]
    # times[i] é o (inicio, fim) da linha L{i+1}.
    assert times == [(0.0, 5.0), (5.0, 10.0), (10.0, 11.0),
                     (20.0, 25.0), (25.0, 26.0)]


def test_linhas_respeitam_limites_do_bloco():
    linhas, times = _linhas_do_bloco(_transcricao(), _eventos(), 0.0, 12.0)
    assert [linha.split()[0] for linha in linhas] == ["L1", "L2", "L3"]
    assert len(times) == 3


def test_converter_linhas_usa_os_segundos_das_linhas():
    _, times = _linhas_do_bloco(_transcricao(), _eventos(), 0.0, 30.0)
    trecho = Trecho(linha_inicio=2, linha_fim=4, nota=8, motivo="zoeira")
    # L2 começa em 5.0s; L4 termina em 25.0s.
    assert _converter_linhas(trecho, times) == (5.0, 25.0)


def test_converter_linhas_descarta_fora_do_intervalo():
    _, times = _linhas_do_bloco(_transcricao(), _eventos(), 0.0, 30.0)
    # Linha 0 e linha 6 não existem (só L1..L5).
    assert _converter_linhas(Trecho(linha_inicio=0, linha_fim=3, nota=8,
                                    motivo="a"), times) is None
    assert _converter_linhas(Trecho(linha_inicio=3, linha_fim=6, nota=8,
                                    motivo="a"), times) is None
    # Ordem trocada também é descartada.
    assert _converter_linhas(Trecho(linha_inicio=4, linha_fim=2, nota=8,
                                    motivo="a"), times) is None


def test_validar_rejeita_tempo_fora_da_duracao_e_nota_invalida():
    assert _validar(10.0, 20.0, 8, 0.0, 30.0) is True
    assert _validar(20.0, 10.0, 8, 0.0, 30.0) is False   # fim <= inicio
    assert _validar(-1.0, 20.0, 8, 0.0, 30.0) is False   # antes do bloco
    assert _validar(10.0, 40.0, 8, 0.0, 30.0) is False   # depois do bloco
    assert _validar(10.0, 12.0, 8, 0.0, 30.0) is False   # curto demais
    assert _validar(10.0, 60.0, 8, 0.0, 30.0) is False   # longo demais
    assert _validar(10.0, 20.0, 11, 0.0, 30.0) is False  # nota inválida


def test_trecho_tem_campos_de_linha():
    campos = Trecho.model_fields
    assert "linha_inicio" in campos
    assert "linha_fim" in campos
    assert campos["linha_inicio"].annotation is int
    assert campos["linha_fim"].annotation is int


def test_segmento_que_cruza_a_borda_do_bloco_entra():
    # Passo 35: segmentos que cruzam a borda do bloco também entram.
    transcricao = {
        "duracao": 30.0,
        "segmentos": [
            {"inicio": 5.0, "fim": 15.0, "texto": "cruza o começo"},
            {"inicio": 18.0, "fim": 25.0, "texto": "cruza o fim"},
            {"inicio": 0.0, "fim": 5.0, "texto": "inteiro antes"},
            {"inicio": 25.0, "fim": 30.0, "texto": "inteiro depois"},
        ],
    }
    linhas, times = _linhas_do_bloco(transcricao, [], 10.0, 20.0)
    assert linhas == ["L1 cruza o começo", "L2 cruza o fim"]
    assert times == [(5.0, 15.0), (18.0, 25.0)]


def test_evento_que_cruza_a_borda_do_bloco_entra():
    # Passo 56: eventos (RISADA/GRITO) seguem o mesmo critério dos segmentos —
    # cruzar a borda do bloco também entra; evento inteiro fora, não.
    transcricao = {"duracao": 30.0, "segmentos": []}
    eventos = [
        {"inicio": 5.0, "fim": 15.0, "tipo": "RISADA"},    # cruza o começo
        {"inicio": 18.0, "fim": 25.0, "tipo": "GRITO"},    # cruza o fim
        {"inicio": 0.0, "fim": 10.0, "tipo": "RISADA"},    # termina na borda
        {"inicio": 20.0, "fim": 30.0, "tipo": "GRITO"},    # começa na borda
        {"inicio": 50.0, "fim": 55.0, "tipo": "RISADA"},   # inteiro depois
    ]
    linhas, times = _linhas_do_bloco(transcricao, eventos, 10.0, 20.0)
    assert linhas == ["L1 *RISADA*", "L2 *GRITO*"]
    assert times == [(5.0, 15.0), (18.0, 25.0)]


def test_validar_usa_limites_das_linhas_enviadas():
    # Passo 35: as linhas enviadas à IA podem ultrapassar o bloco; a validação
    # usa esses limites, não os do bloco.
    assert _validar(8.0, 22.0, 8, 5.0, 25.0) is True
    assert _validar(4.0, 22.0, 8, 5.0, 25.0) is False  # antes da primeira linha


# --- Passo 52: exemplos de humor -------------------------------------------

def _salvar_cortes(pasta, cortes):
    from clipador.util import salvar_json
    pasta.mkdir(parents=True, exist_ok=True)
    salvar_json(pasta / "cortes.json", cortes)


def test_exemplos_humor_ignora_o_video_atual(tmp_path, monkeypatch):
    # Passo 52: a pasta do vídeo em processamento não entra nos exemplos.
    monkeypatch.chdir(tmp_path)
    _salvar_cortes(tmp_path / "saida" / "outro", [
        {"status": "aprovado", "motivo": "motivo-antigo", "categoria": "engracado",
         "inicio": 0.0, "fim": 5.0},
    ])
    _salvar_cortes(tmp_path / "saida" / "atual", [
        {"status": "aprovado", "motivo": "motivo-do-video-atual",
         "categoria": "engracado", "inicio": 0.0, "fim": 5.0},
    ])

    texto = _exemplos_humor(tmp_path / "saida" / "atual")

    assert "motivo-do-video-atual" not in texto
    assert "motivo-antigo" in texto


def test_exemplos_humor_separa_por_categoria(tmp_path, monkeypatch):
    # Passo 52: cada categoria tem seu próprio bloco de exemplos.
    monkeypatch.chdir(tmp_path)
    _salvar_cortes(tmp_path / "saida" / "outro", [
        {"status": "aprovado", "motivo": "motivo-engracado", "categoria": "engracado",
         "inicio": 0.0, "fim": 5.0},
        {"status": "aprovado", "motivo": "motivo-interessante",
         "categoria": "interessante", "inicio": 10.0, "fim": 15.0},
    ])

    texto = _exemplos_humor()

    assert "Exemplos de trechos engracado:" in texto
    assert "Exemplos de trechos interessante:" in texto
    # Cada motivo aparece no bloco da sua categoria.
    bloco_engracado = texto.split("Exemplos de trechos interessante:")[0]
    assert "motivo-engracado" in bloco_engracado
    assert "motivo-interessante" not in bloco_engracado


def test_exemplos_humor_sem_categoria_usa_engracado(tmp_path, monkeypatch):
    # Cortes antigos, sem `categoria`, continuam como exemplos de engracado.
    monkeypatch.chdir(tmp_path)
    _salvar_cortes(tmp_path / "saida" / "outro", [
        {"status": "aprovado", "motivo": "motivo-velho",
         "inicio": 0.0, "fim": 5.0},
    ])

    texto = _exemplos_humor()

    assert "Exemplos de trechos engracado:" in texto
    assert "motivo-velho" in texto