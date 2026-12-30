"""Passo 75: janela própria do Clipador — sobe o servidor numa porta livre e
abre a interface numa janela nativa (`pywebview`). Se o `pywebview` faltar
(ou falhar ao abrir), abre no navegador padrão.

Fechar a janela (ou clicar em "Encerrar" na página) mata o servidor e o
pipeline em andamento: o `main.py` e os `ffmpeg` filhos — no Windows o
`taskkill /T /F` leva a árvore inteira junto.

Uso: `python -m clipador.janela` (o `Clipador.bat` chama este módulo)."""

import os
import socket
import threading
import time


def porta_livre() -> int:
    """Passo 75: uma porta livre em 127.0.0.1 — pede uma ao sistema
    operacional (bind na porta 0) e a solta na hora."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _matar_processos() -> None:
    """Passo 75: mata o pipeline em andamento (a árvore do `main.py` leva os
    ffmpeg filhos). O servidor morre junto com este processo."""
    from clipador import servidor
    with servidor._TRAVA_PROCESSOS:
        pids = [p.pid for p in servidor._PROCESSOS.values()
                if p.poll() is None]
    for pid in pids:
        servidor._matar_pid(pid)


def subir_servidor(porta: int):
    """Passo 75: sobe o servidor em thread de daemon e devolve
    `(server, thread)` — usa o mesmo `app` do `python -m clipador.servidor`."""
    import uvicorn
    from clipador import servidor
    config = uvicorn.Config(servidor.app, host="127.0.0.1",
                            port=porta, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    return server, thread


def _esperar_responder(porta: int, timeout: float = 10.0) -> bool:
    """Passo 75: espera o servidor aceitar conexões na porta (ou desiste no
    prazo)."""
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        try:
            with socket.create_connection(("127.0.0.1", porta), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.05)
    return False


def _abrir_no_navegador(url: str, server, thread) -> None:
    """Passo 75: alternativa — abre no navegador padrão e mantém o processo
    vivo (Ctrl+C encerra tudo, matando o pipeline em andamento)."""
    import webbrowser
    print(f"Abrindo no navegador: {url}")
    webbrowser.open(url)
    try:
        thread.join()
    except KeyboardInterrupt:
        pass
    _matar_processos()
    server.should_exit = True
    os._exit(0)


def abrir_janela() -> None:
    """Passo 75: sobe o servidor numa porta livre e abre a janela do
    Clipador. Sem `pywebview` (ou se ele falhar), abre no navegador."""
    porta = porta_livre()
    url = f"http://127.0.0.1:{porta}"
    server, thread = subir_servidor(porta)
    if not _esperar_responder(porta):
        print("ERRO: o servidor não subiu — veja as mensagens acima.")
        os._exit(1)
    try:
        import webview
    except ImportError:
        print("pywebview indisponível — abrindo no navegador.")
        _abrir_no_navegador(url, server, thread)
        return
    try:
        # Passo 78: a janela abre maximizada (parâmetro do pywebview 5+).
        webview.create_window("Clipador", url, width=1280, height=800,
                              maximized=True)
        webview.start()
    except Exception:
        # pywebview falhou (WebView2 ausente etc.): abre no navegador.
        print("pywebview falhou — abrindo no navegador.")
        _abrir_no_navegador(url, server, thread)
        return
    # Janela fechada: mata o servidor e o pipeline (ffmpeg filhos junto).
    _matar_processos()
    server.should_exit = True
    os._exit(0)


if __name__ == "__main__":
    abrir_janela()