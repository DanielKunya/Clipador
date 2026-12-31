"""Passo 83: proxy gerado em segundo plano e preparação do vídeo na página.

`GET /api/videos/{nome}/proxy` informa o estado (`necessario`, `pronto`,
`progresso`) e dispara a geração do `proxy.mp4` numa thread daemon com o
codec de `util._args_codec()` e `-progress pipe:1`. Enquanto gera, `/midia`
devolve 503 ("Preparando o vídeo…"); quando falha, serve o original e o
erro do `<video>` aparece na tela. No logger `asyncio`, apenas registros
com `ConnectionResetError` são descartados."""

import inspect
import json
import logging
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from clipador import servidor, util  # noqa: E402
from clipador.util import salvar_json  # noqa: E402

DURACAO_FAKE = 100.0


def _sem_nvenc(monkeypatch):
    """Fixa `_args_codec()` no caminho libx264 sem chamar o FFmpeg — os
    testes patcham `servidor.subprocess.Popen`, e `tem_nvenc()` usa
    `subprocess.run` (que passaria pelo Popen falso)."""
    monkeypatch.setattr(util, "tem_nvenc", lambda: False)


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    """Isola o teste num diretório temporário com um vídeo falso de 100 s."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / "teste.mp4").write_bytes(b"video falso")
    pasta = tmp_path / "saida" / "teste"
    pasta.mkdir(parents=True)
    salvar_json(pasta / "transcricao.json",
                {"duracao": DURACAO_FAKE, "segmentos": []})
    salvar_json(pasta / "cortes.json", [])
    monkeypatch.setattr(servidor, "_PROXIES", {})
    app = servidor.criar_app()
    with TestClient(app) as client:
        yield client


class PopenFalso:
    """Substitui o `subprocess.Popen` do ffmpeg: emite linhas de progresso
    dadas e escreve o arquivo de saída em `wait()`."""

    linhas = ()

    def __init__(self, args, **kwargs):
        self.args = args
        self.stdout = iter(self.linhas)

    def wait(self):
        destino = Path(self.args[-1])
        if self.linhas != ["FALHA"]:
            destino.write_bytes(b"proxy falso")
        return 1 if self.linhas == ["FALHA"] else 0


# ------------------------------------------------------------------- /proxy


def test_proxy_codec_ok_nao_precisa_de_proxy(cliente, monkeypatch):
    monkeypatch.setattr(servidor, "_codec_e_navegavel", lambda video: True)
    estado = cliente.get("/api/videos/teste.mp4/proxy").json()
    assert estado == {"necessario": False, "pronto": True, "progresso": None}
    # Nenhum trabalho em segundo plano para vídeo navegável.
    assert servidor._PROXIES == {}


def test_proxy_video_inexistente_devolve_404(cliente):
    assert cliente.get("/api/videos/nao.mp4/proxy").status_code == 404


def test_proxy_codec_ruim_dispara_geracao_em_segundo_plano(cliente, tmp_path,
                                                           monkeypatch):
    _sem_nvenc(monkeypatch)
    monkeypatch.setattr(servidor, "_codec_e_navegavel", lambda video: False)
    monkeypatch.setattr(servidor.audio, "faixas_a_usar", lambda video: [0])
    monkeypatch.setattr(servidor.subprocess, "Popen", PopenFalso)
    estado = cliente.get("/api/videos/teste.mp4/proxy").json()
    assert estado["necessario"] is True
    assert estado["pronto"] is False
    registro = servidor._PROXIES["teste.mp4"]
    registro["thread"].join(timeout=5)
    assert not registro["thread"].is_alive()
    assert registro["erro"] is False
    assert (tmp_path / "saida" / "teste" / "proxy.mp4").is_file()
    # Pronto: a próxima consulta devolve 100% e não gera de novo.
    estado = cliente.get("/api/videos/teste.mp4/proxy").json()
    assert estado == {"necessario": True, "pronto": True, "progresso": 100.0}


def test_proxy_gera_com_o_codec_de_args_codec(cliente, tmp_path,
                                              monkeypatch):
    # Passo 83: o proxy usa `util._args_codec()` (NVENC quando há GPU).
    _sem_nvenc(monkeypatch)
    chamadas = []

    class PopenComRegistro(PopenFalso):
        def __init__(self, args, **kwargs):
            super().__init__(args, **kwargs)
            chamadas.append(args)

    monkeypatch.setattr(servidor, "_codec_e_navegavel", lambda video: False)
    monkeypatch.setattr(servidor.audio, "faixas_a_usar", lambda video: [0])
    monkeypatch.setattr(servidor.subprocess, "Popen", PopenComRegistro)
    cliente.get("/api/videos/teste.mp4/proxy")
    servidor._PROXIES["teste.mp4"]["thread"].join(timeout=5)
    args = chamadas[0]
    for pedaco in util._args_codec():
        assert pedaco in args
    assert "scale=-2:720" in args
    assert "-c:a" in args and "aac" in args


# ------------------------------------------------------------------- /midia


def test_midia_503_enquanto_o_proxy_gera(cliente, monkeypatch):
    _sem_nvenc(monkeypatch)
    monkeypatch.setattr(servidor, "_codec_e_navegavel", lambda video: False)
    monkeypatch.setattr(servidor.audio, "faixas_a_usar", lambda video: [0])
    monkeypatch.setattr(servidor.subprocess, "Popen", PopenFalso)
    resposta = cliente.get("/api/videos/teste.mp4/midia")
    assert resposta.status_code == 503
    assert resposta.json()["detail"] == "Preparando o vídeo…"
    servidor._PROXIES["teste.mp4"]["thread"].join(timeout=5)
    resposta = cliente.get("/api/videos/teste.mp4/midia")
    assert resposta.status_code == 200
    assert resposta.content == b"proxy falso"


def test_midia_serve_o_original_quando_o_proxy_falhou(cliente, monkeypatch):
    _sem_nvenc(monkeypatch)
    monkeypatch.setattr(servidor, "_codec_e_navegavel", lambda video: False)
    monkeypatch.setattr(servidor.audio, "faixas_a_usar", lambda video: [0])

    class PopenFalho(PopenFalso):
        linhas = ["FALHA"]

    monkeypatch.setattr(servidor.subprocess, "Popen", PopenFalho)
    resposta = cliente.get("/api/videos/teste.mp4/midia")
    assert resposta.status_code == 503
    registro = servidor._PROXIES["teste.mp4"]
    registro["thread"].join(timeout=5)
    assert registro["erro"] is True
    # Falhou: serve o original — se o navegador não tocar, o erro do
    # `<video>` aparece na tela (Passo 83).
    resposta = cliente.get("/api/videos/teste.mp4/midia")
    assert resposta.status_code == 200
    assert resposta.content == b"video falso"
    estado = cliente.get("/api/videos/teste.mp4/proxy").json()
    assert estado["pronto"] is True  # a página para de mostrar "Preparando…"


# ------------------------------------------------------------- _gerar_proxy


def _preparar(tmp_path):
    video = tmp_path / "videos" / "teste.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"video falso")
    pasta = tmp_path / "saida" / "teste"
    pasta.mkdir(parents=True, exist_ok=True)
    salvar_json(pasta / "transcricao.json", {"duracao": DURACAO_FAKE})
    return video, pasta / "proxy.tmp.mp4", pasta


def test_gerar_proxy_ler_o_progresso_do_ffmpeg(tmp_path, monkeypatch):
    # `out_time_ms` do ffmpeg está em microssegundos: 75 s de 100 s = 75%.
    video, destino, pasta = _preparar(tmp_path)
    _sem_nvenc(monkeypatch)
    monkeypatch.setattr(servidor.audio, "faixas_a_usar", lambda v: [0])

    class PopenProgresso(PopenFalso):
        linhas = ["out_time_ms=25000000\n", "out_time_ms=75000000\n",
                  "progress=end\n"]

    monkeypatch.setattr(servidor.subprocess, "Popen", PopenProgresso)
    progresso = {"valor": None}
    servidor._gerar_proxy(video, destino, progresso)
    assert progresso["valor"] == 75.0
    assert destino.is_file()  # o falso ffmpeg escreveu no destino


def test_progresso_do_proxy_fica_no_maximo_99(tmp_path, monkeypatch):
    video, destino, pasta = _preparar(tmp_path)
    _sem_nvenc(monkeypatch)
    monkeypatch.setattr(servidor.audio, "faixas_a_usar", lambda v: [0])

    class PopenEstourado(PopenFalso):
        linhas = ["out_time_ms=150000000\n"]  # 150 s > 100 s de duração

    monkeypatch.setattr(servidor.subprocess, "Popen", PopenEstourado)
    progresso = {"valor": None}
    servidor._gerar_proxy(video, destino, progresso)
    assert progresso["valor"] == 99.0


def test_gerar_proxy_sem_progresso_usa_subprocess_run(tmp_path, monkeypatch):
    # Sem `progresso`, mantém o caminho do Passo 67: `subprocess.run`,
    # sem `-progress pipe:1`.
    video, destino, pasta = _preparar(tmp_path)
    chamadas = []

    def falso_run(args, **kwargs):
        chamadas.append(args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(util, "tem_nvenc", lambda: False)
    monkeypatch.setattr(servidor.subprocess, "run", falso_run)
    monkeypatch.setattr(servidor.audio, "faixas_a_usar", lambda v: [0])
    servidor._gerar_proxy(video, destino)
    assert len(chamadas) == 1
    assert chamadas[0][0] == "ffmpeg"
    assert str(destino) == chamadas[0][-1]
    assert "-progress" not in chamadas[0]


def test_duracao_conhecida_preferencia_e_fallback(tmp_path, monkeypatch):
    video = tmp_path / "x.mp4"
    video.write_bytes(b"v")
    pasta = tmp_path / "saida"
    pasta.mkdir()

    # Sem transcricao.json: cai no ffprobe.
    def falso_ffprobe(args, **kwargs):
        info = {"format": {"duration": "42.5"}}
        return subprocess.CompletedProcess(args, 0, json.dumps(info), "")

    monkeypatch.setattr(servidor.subprocess, "run", falso_ffprobe)
    assert servidor._duracao_conhecida(video, pasta) == 42.5

    # Com transcricao.json: usa a duração dele, sem chamar ffprobe.
    salvar_json(pasta / "transcricao.json", {"duracao": 7.0})

    def nunca(args, **kwargs):
        raise AssertionError("não devia chamar ffprobe")

    monkeypatch.setattr(servidor.subprocess, "run", nunca)
    assert servidor._duracao_conhecida(video, pasta) == 7.0


def test_duracao_conhecida_sem_fontes_devolve_none(tmp_path, monkeypatch):
    video = tmp_path / "x.mp4"
    video.write_bytes(b"v")
    pasta = tmp_path / "saida"
    pasta.mkdir()

    def falso_ffprobe(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(servidor.subprocess, "run", falso_ffprobe)
    assert servidor._duracao_conhecida(video, pasta) is None


# ------------------------------------------------- filtro do logger asyncio


def _registro(msg, exc_info=None):
    return logging.LogRecord("asyncio", logging.INFO, __file__, 1,
                             msg, None, exc_info)


def test_filtro_descarta_apenas_connection_reset():
    filtro = servidor._FiltroConnectionReset()
    # Mensagem citando o erro.
    assert filtro.filter(
        _registro("Task was destroyed: ConnectionResetError")) is False
    # Exceção ConnectionResetError no exc_info.
    assert filtro.filter(
        _registro("Task exception was never retrieved",
                  (ConnectionResetError, ConnectionResetError(), None))
    ) is False
    # Registro comum passa.
    assert filtro.filter(_registro("executando etapa")) is True
    # Outra exceção passa.
    assert filtro.filter(
        _registro("falha", (ValueError, ValueError(), None))
    ) is True


def test_instalar_filtro_asyncio_e_idempotente():
    logger = logging.getLogger("asyncio")
    try:
        servidor._instalar_filtro_asyncio()
        servidor._instalar_filtro_asyncio()
        meus = [f for f in logger.filters
                if isinstance(f, servidor._FiltroConnectionReset)]
        assert len(meus) == 1
    finally:
        logger.filters = [f for f in logger.filters
                          if not isinstance(f, servidor._FiltroConnectionReset)]


def test_iniciar_instala_o_filtro_do_asyncio():
    fonte = inspect.getsource(servidor.iniciar)
    assert "_instalar_filtro_asyncio()" in fonte