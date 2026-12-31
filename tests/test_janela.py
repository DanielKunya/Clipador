"""Passo 75: janela própria — `clipador.janela` sobe o servidor numa porta
livre e abre com pywebview (ou no navegador, se faltar); fechar a janela ou
"Encerrar" mata o servidor, o `main.py` e os ffmpeg. Os testes nunca sobem
servidor de verdade nem matam processo real: tudo é monkeypatch."""

import inspect
import os
import socket
import sys
import time
import types
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from clipador import janela, regras, servidor  # noqa: E402


class _ProcFalso:
    """Parece um `subprocess.Popen`: `poll()` devolve None enquanto roda."""

    def __init__(self, pid: int, codigo):
        self.pid = pid
        self._codigo = codigo

    def poll(self):
        return self._codigo


class _ServidorFalso:
    should_exit = False


class _ThreadFalso:
    def join(self, timeout=None):
        pass


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    """Isola o teste num diretório temporário (sem vídeos)."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "videos").mkdir()
    with TestClient(servidor.criar_app()) as client:
        yield client


# --- porta livre -------------------------------------------------------------

def test_porta_livre_devolve_porta_livre():
    porta = janela.porta_livre()
    assert isinstance(porta, int)
    assert 1024 < porta < 65536
    # A porta devolvida está mesmo livre: dá para fazer bind nela.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", porta))


def test_esperar_responder_da_falso_para_porta_fechada():
    porta = janela.porta_livre()
    assert janela._esperar_responder(porta, timeout=0.2) is False


def test_esperar_responder_da_verdadeiro_com_socket_escutando():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    try:
        porta = s.getsockname()[1]
        assert janela._esperar_responder(porta, timeout=1.0) is True
    finally:
        s.close()


# --- matar processos ---------------------------------------------------------

def test_matar_pid_no_windows_usa_taskkill_em_arvore(monkeypatch):
    chamadas = []
    monkeypatch.setattr(servidor.os, "name", "nt")
    monkeypatch.setattr(servidor.subprocess, "run",
                        lambda cmd, **kw: chamadas.append(cmd))
    servidor._matar_pid(123)
    assert chamadas == [["taskkill", "/PID", "123", "/T", "/F"]]


def test_matar_pid_fora_do_windows_usa_sigkill(monkeypatch):
    kills = []
    monkeypatch.setattr(servidor.os, "name", "posix")
    monkeypatch.setattr(servidor.os, "kill",
                        lambda pid, sig: kills.append((pid, sig)))
    servidor._matar_pid(456)
    assert kills == [(456, 9)]


def test_matar_pid_ignora_processo_já_morto(monkeypatch):
    def explode(pid, sig):
        raise OSError("processo não existe")
    monkeypatch.setattr(servidor.os, "name", "posix")
    monkeypatch.setattr(servidor.os, "kill", explode)
    servidor._matar_pid(789)  # não levanta


def test_matar_processos_matara_so_os_vivos(monkeypatch):
    kills = []
    monkeypatch.setattr(servidor, "_PROCESSOS", {
        "a.mp4": _ProcFalso(11, None),  # rodando
        "b.mp4": _ProcFalso(22, 0),     # já terminou
    })
    monkeypatch.setattr(servidor, "_matar_pid", kills.append)
    janela._matar_processos()
    assert kills == [11]


def test_encerrar_servidor_mata_vivos_e_sai(monkeypatch):
    kills = []
    saida = {}
    monkeypatch.setattr(servidor, "_PROCESSOS", {
        "a.mp4": _ProcFalso(11, None),
        "b.mp4": _ProcFalso(22, 0),
    })
    monkeypatch.setattr(servidor, "_matar_pid", kills.append)
    monkeypatch.setattr(servidor.os, "_exit",
                        lambda codigo: saida.update(codigo=codigo))
    servidor.encerrar_servidor()
    # Passo 85: depois do pipeline, a própria árvore do servidor vai junto
    # (o `taskkill /T /F` leva os ffmpeg lançados direto por ele).
    assert kills == [11, os.getpid()]
    assert saida == {"codigo": 0}


# --- endpoint /api/encerrar --------------------------------------------------

def test_endpoint_encerrar_responde_e_cha_a_morte(cliente, monkeypatch):
    chamadas = []
    monkeypatch.setattr(servidor, "_ATRASO_ENCERRAR", 0.01)
    # A morte real daria `os._exit` no pytest: registra e para por aqui.
    monkeypatch.setattr(servidor, "encerrar_servidor",
                        lambda: chamadas.append(True))
    resposta = cliente.post("/api/encerrar")
    assert resposta.status_code == 200
    assert resposta.json() == {"encerrado": True}
    for _ in range(200):
        if chamadas:
            break
        time.sleep(0.01)
    assert chamadas == [True]


# --- abrir_janela ------------------------------------------------------------

def _preparar_falsos(monkeypatch, eventos):
    monkeypatch.setattr(janela, "subir_servidor",
                        lambda porta: (_ServidorFalso(), _ThreadFalso()))
    monkeypatch.setattr(janela, "_esperar_responder",
                        lambda porta, timeout=10.0: True)
    monkeypatch.setattr(janela, "_matar_processos",
                        lambda: eventos.append(("matar",)))
    monkeypatch.setattr(janela.os, "_exit",
                        lambda codigo: eventos.append(("exit", codigo)))


def _webview_falso(eventos, falha=None):
    mod = types.ModuleType("webview")

    def criar_janela(titulo, url, **kw):
        eventos.append(("janela", titulo, url, kw))

    def start(*args, **kw):
        eventos.append(("start",))
        if falha is not None:
            raise falha

    mod.create_window = criar_janela
    mod.start = start
    return mod


def test_abrir_janela_com_pywebview_abre_janela_e_matra_ao_fechar(monkeypatch):
    eventos = []
    monkeypatch.setitem(sys.modules, "webview", _webview_falso(eventos))
    _preparar_falsos(monkeypatch, eventos)
    janela.abrir_janela()
    assert eventos[0][0] == "janela"
    assert eventos[0][1] == "Clipador"
    assert eventos[0][2].startswith("http://127.0.0.1:")
    # Passo 78: a janela abre maximizada.
    assert eventos[0][3].get("maximized") is True
    assert ("start",) in eventos
    # Janela fechada -> mata o pipeline e o processo sai com código 0.
    assert eventos[-2:] == [("matar",), ("exit", 0)]


def test_abrir_janela_sem_pywebview_abre_no_navegador(monkeypatch):
    import webbrowser
    eventos = []
    # `sys.modules` com None faz o `import webview` lançar ImportError.
    monkeypatch.setitem(sys.modules, "webview", None)
    monkeypatch.setattr(webbrowser, "open",
                        lambda url: eventos.append(("navegador", url)))
    _preparar_falsos(monkeypatch, eventos)
    janela.abrir_janela()
    assert eventos[0][0] == "navegador"
    assert eventos[0][1].startswith("http://127.0.0.1:")
    assert eventos[-2:] == [("matar",), ("exit", 0)]


def test_abrir_janela_pywebview_que_broken_cai_no_navegador(monkeypatch):
    import webbrowser
    eventos = []
    monkeypatch.setitem(sys.modules, "webview",
                        _webview_falso(eventos, falha=RuntimeError("sem WebView2")))
    monkeypatch.setattr(webbrowser, "open",
                        lambda url: eventos.append(("navegador", url)))
    _preparar_falsos(monkeypatch, eventos)
    janela.abrir_janela()
    # A janela foi criada, mas o start() falhou -> cai no navegador.
    assert eventos[0][0] == "janela"
    assert eventos[1] == ("start",)
    assert eventos[2][0] == "navegador"
    assert eventos[2][1].startswith("http://127.0.0.1:")
    assert eventos[-2:] == [("matar",), ("exit", 0)]


def test_abrir_janela_com_servidor_morto_sai_com_erro(monkeypatch):
    saida = []

    def _sair(codigo):
        saida.append(codigo)
        raise SystemExit(codigo)  # o os._exit real nunca retorna

    monkeypatch.setattr(janela, "subir_servidor",
                        lambda porta: (_ServidorFalso(), _ThreadFalso()))
    monkeypatch.setattr(janela, "_esperar_responder",
                        lambda porta, timeout=10.0: False)
    monkeypatch.setattr(janela.os, "_exit", _sair)
    with pytest.raises(SystemExit):
        janela.abrir_janela()
    assert saida == [1]


# --- integração com o resto --------------------------------------------------

def test_iniciar_do_servidor_aceita_porta():
    params = inspect.signature(servidor.iniciar).parameters
    assert "porta" in params
    assert params["porta"].default == 8765


def test_regras_compartilhadas_entre_as_telas():
    # O servidor e a revisão Gradio usam os mesmos objetos (mesma regra).
    # Passo 77: a lista fixa de motivos saiu do servidor (motivo livre via
    # `motivo_usuario`); `regras.MOTIVOS_DESCARTE` fica só para `revisar.py`.
    assert not hasattr(servidor, "MOTIVOS_DESCARTE")
    assert servidor._mudou_tempos is regras.mudou_tempos
    assert servidor._redistribuir_palavras is regras.redistribuir_palavras