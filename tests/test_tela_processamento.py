"""Passo 80: tela de processamento — a rota /processamento passou a trazer
`ordem` (as etapas de `main.ETAPAS`, na ordem da tela) e `blocos`
(progresso de "Encontrar momentos": feitos/total, do Passo 76). Os campos
antigos (processando, etapa, codigo, aviso, linhas) continuam iguais.
Os testes isolam tudo em diretório temporário."""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from clipador import notas, servidor  # noqa: E402
from clipador.util import salvar_json  # noqa: E402

DURACAO_FAKE = 100.0


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    """Diretório temporário com um vídeo falso de 100 s já transcrito."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / "teste.mp4").write_bytes(b"video falso")
    pasta = tmp_path / "saida" / "teste"
    pasta.mkdir(parents=True)
    salvar_json(pasta / "transcricao.json",
                {"duracao": DURACAO_FAKE,
                 "segmentos": [{"inicio": 10.0, "fim": 20.0,
                                "texto": "ola tudo bem"}]})
    app = servidor.criar_app()
    with TestClient(app) as client:
        yield client


def _total_blocos(duracao: float) -> int:
    """Espera-se o total de blocos da etapa "notas" (Passo 76)."""
    return len(notas._montar_blocos(duracao))


def test_processamento_traz_ordem_das_etapas(cliente):
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo["ordem"] == main.ETAPAS


def test_processamento_blocos_zero_de_inicio(cliente):
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo["blocos"] == {"feitos": 0, "total": _total_blocos(DURACAO_FAKE)}


def test_processamento_blocos_contam_os_parciais(cliente, tmp_path):
    # Passo 76: `notas_parciais.json` ganha uma entrada por bloco pronto.
    parciais = {"0.0": {"inicio": 0.0, "fim": 240.0, "falhou": False,
                        "trechos": []}}
    salvar_json(tmp_path / "saida" / "teste" / "notas_parciais.json", parciais)
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo["blocos"]["feitos"] == 1


def test_processamento_blocos_none_sem_transcricao(tmp_path, monkeypatch):
    # Vídeo em videos/ mas sem pasta de saída: a etapa nem começou.
    monkeypatch.chdir(tmp_path)
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / "sozinho.mp4").write_bytes(b"video falso")
    app = servidor.criar_app()
    with TestClient(app) as client:
        corpo = client.get("/api/videos/sozinho.mp4/processamento").json()
    assert corpo["blocos"] is None


def test_processamento_blocos_parciais_corrompidos(cliente, tmp_path):
    # Arquivo quebrado não derruba a rota: feito 0, total normal.
    (tmp_path / "saida" / "teste" / "notas_parciais.json").write_text(
        "{ isso não é json", encoding="utf-8")
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo["blocos"] == {"feitos": 0, "total": _total_blocos(DURACAO_FAKE)}


def test_processamento_sem_duracao_da_transcricao(cliente, tmp_path):
    salvar_json(tmp_path / "saida" / "teste" / "transcricao.json",
                {"segmentos": []})
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo["blocos"] == {"feitos": 0, "total": 0}


def test_processamento_mantem_os_campos_antigos(cliente):
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo["processando"] is False
    assert corpo["etapa"] == main.ETAPAS[0]  # sem progresso.json
    assert corpo["codigo"] is None
    assert corpo["aviso"] is None
    assert corpo["linhas"] == []