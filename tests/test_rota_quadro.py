"""Passo 82: rota GET /api/videos/{nome}/quadro?t=SEGUNDOS — um JPG de
160px gerado com `ffmpeg -ss t -frames:v 1`, em cache em
`saida/<nome>/quadros_linha/` (no máximo dois ffmpeg por vez). O tempo
nunca é negativo e, conhecendo a duração (transcricao.json), não passa do
fim. Os testes isolam tudo em diretório temporário e fingem o ffmpeg."""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from clipador import servidor  # noqa: E402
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


@pytest.fixture
def chamadas_ffmpeg(monkeypatch):
    """Finge o `ffmpeg`: grava bytes no último argumento (o arquivo de
    saída) e conta quantas vezes foi chamado."""
    chamadas = []

    def falso_run(args, **kwargs):
        chamadas.append(list(args))
        Path(args[-1]).write_bytes(b"jpg falso")

    class Resultado:
        returncode = 0
        stdout = ""
        stderr = ""

    falso_run.__name__ = "falso_run"
    monkeypatch.setattr(servidor.subprocess, "run", falso_run)
    return chamadas


def test_quadro_gera_jpg_e_responde(cliente, chamadas_ffmpeg):
    resposta = cliente.get("/api/videos/teste.mp4/quadro", params={"t": 5})
    assert resposta.status_code == 200
    assert resposta.headers["content-type"] == "image/jpeg"
    assert len(chamadas_ffmpeg) == 1
    args = chamadas_ffmpeg[0]
    assert args[0] == "ffmpeg"
    assert "-ss" in args and args[args.index("-ss") + 1] == "5.0"
    assert "-frames:v" in args
    assert "scale=160:-2" in args
    caminho = Path("saida/teste/quadros_linha/quadro_5.0.jpg")
    assert caminho.is_file()


def test_quadro_usa_o_cache(cliente, chamadas_ffmpeg, tmp_path):
    cliente.get("/api/videos/teste.mp4/quadro", params={"t": 5})
    cliente.get("/api/videos/teste.mp4/quadro", params={"t": 5})
    # Segunda chamada vem do arquivo já gravado (ffmpeg roda uma única vez).
    assert len(chamadas_ffmpeg) == 1


def test_quadro_arredonda_para_0_1(cliente, chamadas_ffmpeg):
    cliente.get("/api/videos/teste.mp4/quadro", params={"t": 5.04})
    args = chamadas_ffmpeg[0]
    assert args[args.index("-ss") + 1] == "5.0"


def test_quadro_tempo_negativo_vira_zero(cliente, chamadas_ffmpeg):
    cliente.get("/api/videos/teste.mp4/quadro", params={"t": -10})
    args = chamadas_ffmpeg[0]
    assert args[args.index("-ss") + 1] == "0.0"


def test_quadro_nao_passa_do_fim(cliente, chamadas_ffmpeg):
    # Duração 100 s: t=150 é limitado a 99,9 (o último quadro válido).
    cliente.get("/api/videos/teste.mp4/quadro", params={"t": 150})
    args = chamadas_ffmpeg[0]
    assert args[args.index("-ss") + 1] == "99.9"


def test_quadro_sem_transcricao_nao_limita(cliente, tmp_path,
                                           chamadas_ffmpeg):
    # Sem transcricao.json não há duração conhecida: o tempo passa direto.
    (tmp_path / "saida" / "teste" / "transcricao.json").unlink()
    cliente.get("/api/videos/teste.mp4/quadro", params={"t": 500})
    args = chamadas_ffmpeg[0]
    assert args[args.index("-ss") + 1] == "500.0"


def test_quadro_ffmpeg_falhe_devolve_422(cliente, monkeypatch, tmp_path):
    def falso_run(args, **kwargs):
        raise servidor.subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(servidor.subprocess, "run", falso_run)
    resposta = cliente.get("/api/videos/teste.mp4/quadro", params={"t": 5})
    assert resposta.status_code == 422
    # Nenhum arquivo tmp órfão nem jpg incompleto para trás.
    quadros = list((tmp_path / "saida" / "teste" / "quadros_linha").glob("*"))
    assert quadros == []


def test_quadro_video_desconhecido_da_404(cliente, chamadas_ffmpeg):
    resposta = cliente.get("/api/videos/nao_existe.mp4/quadro",
                           params={"t": 5})
    assert resposta.status_code == 404
    assert chamadas_ffmpeg == []