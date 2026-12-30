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


# --- Passo 77: exemplos com o motivo escrito pelo usuário --------------------

def test_exemplos_humor_inclui_motivo_escrito_marcas_e_duracao(tmp_path, monkeypatch):
    # Passo 77: o exemplo leva o motivo que o usuário escreveu, as marcas e
    # a mudança de duração que ele fez nos tempos.
    monkeypatch.chdir(tmp_path)
    _salvar_cortes(tmp_path / "saida" / "outro", [
        {"status": "aprovado", "motivo": "motivo-ia", "categoria": "engracado",
         "inicio": 10.0, "fim": 40.0, "inicio_ia": 8.0, "fim_ia": 42.0,
         "motivo_usuario": "muito engraçado", "marcas": ["engracado"]},
    ])

    texto = _exemplos_humor()

    assert "Motivo do usuário: muito engraçado" in texto
    assert "Marcas: engracado" in texto
    assert "o usuário mudou a duração de 34 s para 30 s" in texto


def test_exemplos_humor_motivo_antigo_conta_como_do_usuario(tmp_path, monkeypatch):
    # Passo 77: cortes antigos com `motivo_descarte`/`motivo_texto` também
    # contam como motivo do usuário.
    monkeypatch.chdir(tmp_path)
    _salvar_cortes(tmp_path / "saida" / "outro", [
        {"status": "descartado", "motivo": "motivo-ia", "categoria": "engracado",
         "inicio": 0.0, "fim": 5.0, "motivo_descarte": "outro",
         "motivo_texto": "já vi esse jogo"},
    ])

    texto = _exemplos_humor()

    assert "Motivo do usuário: outro: já vi esse jogo" in texto


def test_exemplos_humor_prioriza_quem_tem_motivo_escrito(tmp_path, monkeypatch):
    # Passo 77: até 5 exemplos, priorizando quem TEM motivo escrito; sem
    # motivo os mais recentes completam a lista.
    monkeypatch.chdir(tmp_path)
    cortes = []
    for i in range(6):
        cortes.append({"status": "aprovado", "motivo": f"sem-motivo-{i}",
                       "categoria": "engracado", "inicio": float(i),
                       "fim": float(i) + 1.0,
                       "avaliado_em": f"2026-01-0{i + 1}T10:00:00"})
    cortes.append({"status": "aprovado", "motivo": "com-motivo",
                   "categoria": "engracado", "inicio": 100.0, "fim": 101.0,
                   "avaliado_em": "2026-02-01T10:00:00",
                   "motivo_usuario": "ri alto"})
    cortes.append({"status": "aprovado", "motivo": "com-motivo-2",
                   "categoria": "engracado", "inicio": 102.0, "fim": 103.0,
                   "avaliado_em": "2026-02-02T10:00:00",
                   "motivo_usuario": "clipes faceis"})
    _salvar_cortes(tmp_path / "saida" / "outro", cortes)

    texto = _exemplos_humor()

    # Os dois com motivo escrito entram, mesmo sendo mais novos.
    assert "com-motivo" in texto
    assert "com-motivo-2" in texto
    # Sem motivo escrito: entram só os 3 mais recentes (5 - 2 com motivo).
    assert "sem-motivo-5" in texto
    assert "sem-motivo-3" in texto
    assert "sem-motivo-0" not in texto


# --- Passo 76: notas parciais, 20% de falha e "bloco N de M" ----------------

import json  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from clipador import notas as notas_mod  # noqa: E402
from clipador.util import ler_json, salvar_json  # noqa: E402


def _resposta_ok():
    conteudo = json.dumps({"trechos": [
        {"linha_inicio": 1, "linha_fim": 1, "nota": 8,
         "motivo": "zoeira", "categoria": "engracado"},
    ]})
    return SimpleNamespace(message=SimpleNamespace(content=conteudo))


def _fake_ollama(monkeypatch, falhar_em=None):
    """Troca `ollama.chat` por um fake; devolve a lista de conteúdos recebidos.
    `falhar_em`: se o bloco contiver essa substring, o chat levanta erro."""
    chamadas = []

    def chat(**kwargs):
        conteudo = kwargs["messages"][-1]["content"]
        chamadas.append(conteudo)
        if falhar_em is not None and falhar_em in conteudo:
            raise RuntimeError("IA fora do ar")
        return _resposta_ok()

    monkeypatch.setattr(notas_mod.ollama, "chat", chat)
    return chamadas


def _pasta_com_transcricao(tmp_path, duracao, segmentos):
    pasta = tmp_path / "saida" / "v"
    pasta.mkdir(parents=True)
    salvar_json(pasta / "transcricao.json",
                {"duracao": duracao, "segmentos": segmentos})
    return pasta


def test_parciais_salvos_bloco_a_bloco_e_imprime_bloco_de_total(
        tmp_path, monkeypatch, capsys):
    # Passo 76: cada bloco pronto vai para notas_parciais.json e o progresso
    # aparece como "bloco N de M".
    monkeypatch.chdir(tmp_path)
    pasta = _pasta_com_transcricao(
        tmp_path, 10.0, [{"inicio": 0.0, "fim": 10.0, "texto": "oi"}])
    chamadas = _fake_ollama(monkeypatch)

    notas_mod.executar(tmp_path / "video.mp4", pasta)

    assert len(chamadas) == 1
    assert "bloco 1 de 1" in capsys.readouterr().out
    parciais = ler_json(pasta / "notas_parciais.json")
    assert list(parciais.values()) == [
        {"inicio": 0.0, "fim": 240.0, "falhou": False,
         "trechos": [{"inicio": 0.0, "fim": 10.0, "nota": 8,
                      "motivo": "zoeira", "categoria": "engracado"}]}]
    # candidatos.json continua no formato antigo.
    assert ler_json(pasta / "candidatos.json") == [
        {"inicio": 0.0, "fim": 10.0, "nota": 8,
         "motivo": "zoeira", "categoria": "engracado"}]


def test_executar_de_novo_pula_blocos_prontos(tmp_path, monkeypatch, capsys):
    # Passo 76: segunda execução não chama a IA para bloco pronto.
    monkeypatch.chdir(tmp_path)
    pasta = _pasta_com_transcricao(
        tmp_path, 10.0, [{"inicio": 0.0, "fim": 10.0, "texto": "oi"}])
    _fake_ollama(monkeypatch)
    notas_mod.executar(tmp_path / "video.mp4", pasta)
    capsys.readouterr()

    chamadas = _fake_ollama(monkeypatch, falhar_em="qualquer")
    notas_mod.executar(tmp_path / "video.mp4", pasta)

    assert chamadas == []  # a IA nem foi chamada
    assert "já está pronto" in capsys.readouterr().out


def test_bloco_falhado_e_refito_na_proxima_execucao(tmp_path, monkeypatch):
    # Passo 76: bloco falhado não é pulado — na execução seguinte é refito.
    monkeypatch.chdir(tmp_path)
    # Blocos: (0, 240) e (210, 280). O primeiro só tem "primeira", o segundo
    # só tem "segunda".
    pasta = _pasta_com_transcricao(tmp_path, 280.0, [
        {"inicio": 0.0, "fim": 10.0, "texto": "primeira"},
        {"inicio": 250.0, "fim": 260.0, "texto": "segunda"},
    ])
    video = tmp_path / "video.mp4"

    # 1 de 2 blocos falha = 50% > 20% → a etapa derruba.
    _fake_ollama(monkeypatch, falhar_em="primeira")
    with pytest.raises(SystemExit):
        notas_mod.executar(video, pasta)
    parciais = ler_json(pasta / "notas_parciais.json")
    assert parciais["0.0"]["falhou"] is True
    assert parciais["210.0"]["falhou"] is False
    assert len(ler_json(pasta / "candidatos.json")) == 1

    # Segunda execução: só o bloco falhado é refeito.
    chamadas = _fake_ollama(monkeypatch)
    notas_mod.executar(video, pasta)
    assert len(chamadas) == 1
    parciais = ler_json(pasta / "notas_parciais.json")
    assert parciais["0.0"]["falhou"] is False
    assert len(ler_json(pasta / "candidatos.json")) == 2


def test_falha_abaixo_de_20_porcento_so_avisa(tmp_path, monkeypatch, capsys):
    # Passo 76: 1 de 10 blocos falhou (10% ≤ 20%) → AVISO com os horários,
    # sem SystemExit.
    monkeypatch.chdir(tmp_path)
    # 2000 s / passo 210 s → 10 blocos; só o primeiro tem fala.
    pasta = _pasta_com_transcricao(
        tmp_path, 2000.0, [{"inicio": 0.0, "fim": 10.0, "texto": "oi"}])
    _fake_ollama(monkeypatch, falhar_em="oi")

    notas_mod.executar(tmp_path / "video.mp4", pasta)  # não levanta

    saida = capsys.readouterr().out
    assert "AVISO: 1 de 10 blocos falharam" in saida
    assert "horários perdidos: 0s-240s" in saida
    assert ler_json(pasta / "candidatos.json") == []


def test_falha_acima_de_20_porcento_derruba_a_etapa(tmp_path, monkeypatch,
                                                    capsys):
    # Passo 76: 1 de 3 blocos falhou (33% > 20%) → SystemExit.
    monkeypatch.chdir(tmp_path)
    # 500 s → blocos (0,240), (210,450), (420,500).
    pasta = _pasta_com_transcricao(
        tmp_path, 500.0, [{"inicio": 0.0, "fim": 10.0, "texto": "oi"}])
    _fake_ollama(monkeypatch, falhar_em="oi")

    with pytest.raises(SystemExit) as saida:
        notas_mod.executar(tmp_path / "video.mp4", pasta)

    assert "mais de 20%" in str(saida.value)
    assert "0s-240s" in str(saida.value)