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

import main  # Passo 79: EXTENSOES para o seletor de arquivos.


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


class ApiNativa:
    """Passo 79: classe exposta à página como `js_api` do pywebview.

    `escolher_arquivo()` abre o seletor de arquivos do Windows e registra o
    caminho escolhido em `dados/videos.json` (o vídeo NUNCA é copiado). A
    página chama via `window.pywebview.api.escolher_arquivo()`. Devolve
    {escolheu: False} quando o usuário cancela e
    {escolheu, id, nome, caminho, tem_cortes} quando escolhe."""

    def __init__(self) -> None:
        self.janela = None  # preenchida por `abrir_janela` (janela pywebview)

    def escolher_arquivo(self) -> dict:
        caminho = self._perguntar_arquivo()
        if not caminho:
            return {"escolheu": False}
        try:
            from clipador import servidor
            registro = servidor.registrar_video(caminho)
        except ValueError:
            return {"escolheu": False}
        return {"escolheu": True, **registro}

    def _perguntar_arquivo(self) -> str | None:
        """Passo 79: o seletor nativo. Prefere o `create_file_dialog` do
        pywebview 6 (janela já aberta, diálogo nativo do sistema); cai para o
        tkinter quando a janela não está disponível (ou pywebview antigo).
        Devolve o caminho escolhido ou None quando cancelado."""
        extensoes = sorted(main.EXTENSOES) if main.EXTENSOES else [".mp4"]
        janela = self.janela
        if janela is not None and hasattr(janela, "create_file_dialog"):
            try:
                escolha = janela.create_file_dialog(
                    file_types=(
                        "Vídeos (*.mp4 *.mkv *.mov)",
                        "Todos os arquivos (*.*)",
                    ),
                )
            except Exception:
                escolha = None
            if escolha:
                # pywebview 6 devolve tupla de caminhos (ou None no cancelar).
                valor = escolha[0] if isinstance(escolha, (tuple, list)) else escolha
                return str(valor) if valor else None
        # Fallback: tkinter (sempre disponível no Python do Windows).
        try:
            import tkinter as tk
            from tkinter import filedialog
            raiz = tk.Tk()
            raiz.withdraw()
            raiz.attributes("-topmost", True)
            try:
                escolha = filedialog.askopenfilename(
                    title="Escolha o vídeo",
                    filetypes=[("Vídeos", " ".join(f"*{e}" for e in extensoes)),
                               ("Todos os arquivos", "*.*")])
            finally:
                raiz.destroy()
        except Exception:
            return None
        return escolha or None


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
        # Passo 79: `js_api` dá à página o seletor nativo de arquivos
        # (`window.pywebview.api.escolher_arquivo()`).
        api = ApiNativa()
        janela = webview.create_window("Clipador", url, width=1280, height=800,
                                       maximized=True, js_api=api)
        api.janela = janela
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
    try:
        abrir_janela()
    except ModuleNotFoundError as exc:
        # Passo 86 (ambiente): dependência faltando no Python chamado — o
        # caso típico é rodar `python -m clipador.janela` com o Python do
        # sistema em vez do .venv do projeto.
        print(f"Dependência ausente neste Python: {exc.name}")
        print("Use o Clipador.bat (duplo clique) — ele usa o .venv do projeto;")
        print("ou ative o ambiente antes:  .venv\\Scripts\\activate")
        raise SystemExit(1)