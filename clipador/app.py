"""Passos 38, 42, 48, 53 e 55: app Gradio para usar o Clipador sem terminal.
Escolher vídeo, processar, ver a etapa atual e abrir a revisão. Toda a lógica
pesada fica nos módulos existentes: o processamento chama `main.py` e a revisão
chama `clipador.revisar`, ambos por subprocess (nada é duplicado aqui).
Passo 55: o log completo vai para `saida/<video>/processamento.log` e para o
Acordion "Avançado"; a caixa principal mostra só etapas/avisos/erros em
linguagem simples. O botão "Encerrar Clipador" mata os processos filhos
(processamento e revisões) antes de sair."""

import os
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import gradio as gr

# Garante que `import main` funciona não importa de onde o app seja chamado
# (a raiz do projeto é o diretório-pai de `clipador/`).
RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from clipador.util import ler_progresso, pasta_do_video  # noqa: E402
from main import ETAPAS  # noqa: E402

PASTA_VIDEOS = RAIZ / "videos"
EXTENSOES = {".mp4", ".mkv", ".mov"}

# Passo 42: revisões já abertas, `caminho do vídeo -> (processo, porta)`. Se a
# revisão desse vídeo já está aberta, o app não inicia outra: só traz a janela.
_REVISOES_ABERTAS: dict[str, tuple[subprocess.Popen, int]] = {}
# Passo 53: vídeos sendo processados agora (caminho resolvido). Abrir a revisão
# de um vídeo em processamento pode apagar avaliações — o app recusa.
_PROCESSANDO: set[str] = set()
# Passo 55: PID do subprocesso de processamento de cada vídeo (para o botão
# "Encerrar Clipador" matar o processo junto com os ffmpeg).
_PROCESSANDO_PIDS: dict[str, int] = {}
# Passo 55: o Gradio 6 não tem caixa de confirmação; o botão "Encerrar
# Clipador" pede confirmação com dois cliques quando há processamento.
_ENCERRAR_CONFIRMADO = False


def _porta_livre() -> int:
    """Passo 42: escolhe uma porta TCP livre (pede uma ao sistema operacional
    e a libera na hora; o processo de revisão usa essa porta via
    `GRADIO_SERVER_PORT`)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _videos() -> list[str]:
    """Caminhos (string) dos vídeos em `videos/`, em ordem alfabética."""
    if not PASTA_VIDEOS.exists():
        return []
    return sorted(str(p) for p in PASTA_VIDEOS.iterdir()
                  if p.suffix.lower() in EXTENSOES)


def _texto_etapa(video: Path) -> str:
    """Descreve a etapa atual do vídeo lendo `progresso.json` e
    `concluido.txt` (nada é executado, só lido)."""
    if not video.exists():
        return f"Vídeo não encontrado: {video}"
    pasta = pasta_do_video(video)
    if (pasta / "concluido.txt").exists():
        return "Todas as etapas concluídas (concluido.txt existe)."
    progresso = ler_progresso(pasta)
    concluidas = [e for e in ETAPAS if progresso.get(e) == "concluido"]
    pendentes = [e for e in ETAPAS if progresso.get(e) != "concluido"]
    if not pendentes:
        return "Todas as etapas concluídas."
    linhas = [
        f"Etapa atual: {pendentes[0]}",
        f"Concluídas: {len(concluidas)}/{len(ETAPAS)}"
        + (f" ({', '.join(concluidas)})" if concluidas else ""),
        f"Restam: {', '.join(pendentes)}",
    ]
    return "\n".join(linhas)


def _etapa_de(caminho_video: str) -> str:
    """Versão string para ligar aos componentes do Gradio."""
    if not caminho_video:
        return "Escolha um vídeo primeiro."
    return _texto_etapa(Path(caminho_video))


def _linha_simples(linha: str) -> str | None:
    """Passo 55: versão em linguagem simples de uma linha do log do main.py,
    ou `None` quando a linha é detalhe técnico (que fica só no log completo)."""
    l = linha.strip()
    if not l:
        return None
    if l.startswith("=== ") and l.endswith(" ==="):
        return f"Rodando etapa: {l[4:-4]}."
    if l.startswith("pulo "):
        partes = l.split()
        return f"Etapa '{partes[1]}' já estava concluída — pulando."
    if "ERRO" in l or "Erro:" in l:
        return l
    if "AVISO" in l or "Aviso:" in l or "warning" in l.lower():
        return l
    if "Ollama" in l:
        return l
    return None


def _processar(caminho_video: str):
    """Roda `python main.py <video>` em subprocess e transmite a saída linha a
    linha (a lógica do pipeline é toda do main.py). No fim, atualiza também o
    texto da etapa atual. Gerador: cada `yield` atualiza a tela.
    Passo 55: com `PYTHONUNBUFFERED=1`, grava o log completo em
    `saida/<video>/processamento.log` e entrega duas caixas — a simples
    (etapas/avisos/erros) e a crua (tudo)."""
    video = Path(caminho_video) if caminho_video else None
    if video is None or not video.exists():
        aviso = "Escolha um vídeo primeiro."
        yield aviso, "", _etapa_de(caminho_video)
        return
    cmd = [sys.executable, "main.py", str(video)]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    # Passo 53: marca o vídeo como processando; o `finally` remove no fim
    # (sucesso, erro ou interrupção) para liberar a revisão.
    chave = str(video.resolve())
    _PROCESSANDO.add(chave)
    pasta = pasta_do_video(video)
    caminho_log = pasta / "processamento.log"
    try:
        processo = subprocess.Popen(
            cmd, cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", env=env)
        _PROCESSANDO_PIDS[chave] = processo.pid
        log = ""
        simples = ""
        with open(caminho_log, "w", encoding="utf-8") as arquivo:
            for linha in processo.stdout:
                log += linha
                arquivo.write(linha)
                arquivo.flush()
                parte = _linha_simples(linha)
                if parte:
                    simples += parte + "\n"
                yield simples, log, _etapa_de(caminho_video)
            codigo = processo.wait()
        if codigo == 0:
            simples += "Processamento concluído com sucesso."
            yield simples, log, _etapa_de(caminho_video)
        else:
            # Passo 48: o main.py recusa processar com o Ollama fechado ou sem o
            # modelo — mostra o aviso amarelo com a correção.
            if "Abra o Ollama" in log:
                gr.Warning("Abra o Ollama e tente de novo.")
            simples += f"ERRO: main.py terminou com código {codigo}."
            yield simples, log, _etapa_de(caminho_video)
    finally:
        _PROCESSANDO.discard(chave)
        _PROCESSANDO_PIDS.pop(chave, None)


def _encerrar():
    """Passo 55: encerra o Clipador de vez. Mata os processos filhos —
    processamento em andamento e revisões abertas (no Windows via
    `taskkill /PID <pid> /T /F`, que leva os ffmpeg junto) — e sai com 1 s de
    atraso para a mensagem de despedida aparecer."""
    pids = list(_PROCESSANDO_PIDS.values())
    pids += [processo.pid for processo, _ in _REVISOES_ABERTAS.values()]
    for pid in pids:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               capture_output=True)
            else:
                os.kill(pid, 9)
        except OSError:
            pass
    gr.Info("Encerrando o Clipador...")
    threading.Timer(1.0, lambda: os._exit(0)).start()


def _confirmar_encerrar() -> str:
    """Passo 55: com processamento em andamento, o primeiro clique só avisa e
    pede confirmação; o segundo clique (ou qualquer clique sem processamento)
    chama `_encerrar`. Devolve o texto do aviso para a tela."""
    global _ENCERRAR_CONFIRMADO
    if _PROCESSANDO and not _ENCERRAR_CONFIRMADO:
        _ENCERRAR_CONFIRMADO = True
        return ("⚠️ Há um processamento em andamento. Clique em "
                "**Encerrar Clipador** de novo para confirmar — o trabalho "
                "deste vídeo será interrompido.")
    _encerrar()
    return ""


def _abrir_revisao(caminho_video: str):
    """Abre a tela de revisão num processo novo
    (`python -m clipador.revisar <video>`); a tela em si é a de
    `clipador/revisar.py`, sem duplicação. Passo 42: guarda o processo e a
    porta em `_REVISOES_ABERTAS`; se a revisão desse vídeo já está aberta,
    não inicia outra — chama `webbrowser.open` no endereço dela.
    Passo 53: recusa abrir a revisão de um vídeo em processamento (`finally`
    em `_processar` libera)."""
    video = Path(caminho_video) if caminho_video else None
    if video is None or not video.exists():
        gr.Warning("Escolha um vídeo primeiro.")
        return
    chave = str(video.resolve())
    # Passo 53: processar e revisar ao mesmo tempo pode apagar avaliações —
    # recusa abrir a revisão de um vídeo que está processando agora.
    if chave in _PROCESSANDO:
        gr.Warning(f"{video.name} está sendo processado agora. "
                   f"Espere terminar antes de abrir a revisão.")
        return
    aberta = _REVISOES_ABERTAS.get(chave)
    if aberta is not None:
        processo, porta = aberta
        if processo.poll() is None:
            # Já aberta: só traz a janela do navegador para ela.
            webbrowser.open(f"http://127.0.0.1:{porta}")
            gr.Info(f"Revisão de {video.name} já estava aberta — "
                    f"trazendo a janela existente.")
            return
        # O processo morreu; remove para poder abrir de novo.
        del _REVISOES_ABERTAS[chave]
    pasta = pasta_do_video(video)
    if not (pasta / "cortes.json").exists():
        gr.Warning("Este vídeo ainda não tem cortes — processe primeiro "
                   "(cortes.json não existe).")
        return
    porta = _porta_livre()
    env = dict(os.environ, PYTHONIOENCODING="utf-8",
               GRADIO_SERVER_PORT=str(porta))
    processo = subprocess.Popen([sys.executable, "-m", "clipador.revisar", str(video)],
                                cwd=RAIZ, env=env)
    _REVISOES_ABERTAS[chave] = (processo, porta)
    gr.Info(f"Revisão de {video.name} aberta numa nova janela.")


def construir_app() -> gr.Blocks:
    """Monta a interface (separado do launch para facilitar testes)."""
    with gr.Blocks(title="Clipador") as demo:
        gr.Markdown("# Clipador\nEscolha um vídeo, processe e abra a revisão — "
                    "sem precisar do terminal.")
        with gr.Row():
            seletor = gr.Dropdown(choices=_videos(), label="Vídeo", scale=4)
            botao_atualizar = gr.Button("Atualizar lista", scale=1)
        with gr.Row():
            botao_processar = gr.Button("Processar")
            botao_revisar = gr.Button("Abrir revisão")
        etapa = gr.Textbox(label="Etapa atual", value="", lines=4)
        # Passo 55: caixa principal em linguagem simples; o log cru completo
        # fica escondido no Acordion "Avançado" (e em processamento.log).
        log = gr.Textbox(label="Log do processamento", value="", lines=10,
                         max_lines=30)
        with gr.Accordion("Avançado", open=False):
            log_cru = gr.Textbox(label="Log completo (tudo que o main.py "
                                      "imprimiu)", value="", lines=15,
                                 max_lines=40)
        # Passo 55: encerrar o app (com confirmação em dois cliques se
        # estiver processando; o aviso aparece aqui embaixo).
        aviso_encerrar = gr.Markdown(value="")
        botao_encerrar = gr.Button("Encerrar Clipador")

        seletor.change(_etapa_de, inputs=seletor, outputs=etapa)
        botao_atualizar.click(lambda: gr.update(choices=_videos()),
                              inputs=None, outputs=seletor)
        botao_processar.click(_processar, inputs=seletor,
                              outputs=[log, log_cru, etapa])
        botao_revisar.click(_abrir_revisao, inputs=seletor, outputs=None)
        botao_encerrar.click(_confirmar_encerrar, inputs=None,
                             outputs=aviso_encerrar)
    return demo


if __name__ == "__main__":
    construir_app().launch(inbrowser=True)  # sem share=True; Passo 42: abre o navegador