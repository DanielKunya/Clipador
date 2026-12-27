"""Passos 8, 19, 20 e 24: tela de revisão completa dos cortes com Gradio.
Salva status e tempos em cortes.json na hora."""

import subprocess
from datetime import datetime
from pathlib import Path

import gradio as gr

from clipador.cortar import cortar_um
from clipador.util import cli, ler_json, salvar_json


def _rotulos(cortes: list[dict]) -> list[tuple[str, int]]:
    """Passo 20: `id - título - duração - status`, com o índice como valor."""
    return [
        (f"{c['id']} - {c.get('titulo') or '(sem título)'}"
         f" - {c['fim'] - c['inicio']:.1f}s - {c['status']}", i)
        for i, c in enumerate(cortes)
    ]


def _info(corte: dict) -> str:
    return f"Nota: {corte['nota']} — {corte['motivo']} (status: {corte['status']})"


def _falas(corte: dict, transcricao: dict) -> str:
    """Passo 20: falas do trecho com os tempos (segundos do vídeo)."""
    linhas = []
    for seg in transcricao.get("segmentos", []):
        if seg["fim"] <= corte["inicio"] or seg["inicio"] >= corte["fim"]:
            continue
        linhas.append(f"[{seg['inicio']:.1f}s -> {seg['fim']:.1f}s] {seg['texto'].strip()}")
    return "\n".join(linhas) if linhas else "(sem falas no trecho)"


def _miniatura(corte: dict, pasta: Path):
    """Passo 20: caminho da miniatura do corte, se ela existir."""
    caminho = pasta / "clipes" / f"corte_{corte['id']:03d}.jpg"
    return str(caminho) if caminho.exists() else None


def _video(corte: dict):
    arquivo = corte.get("arquivo")
    return arquivo if arquivo and Path(arquivo).exists() else None


def _estados(cortes: list[dict], indice: int, transcricao: dict, pasta: Path):
    """Passo 20: devolve o estado da tela para o corte `indice`."""
    indice = int(indice)
    corte = cortes[indice]
    return (
        gr.Dropdown(choices=_rotulos(cortes), value=indice, label="Cortes"),
        _miniatura(corte, pasta),
        _video(corte),
        _info(corte),
        _falas(corte, transcricao),
        corte["inicio"],
        corte["fim"],
    )


def _proximo_pendente(cortes: list[dict], indice: int) -> int:
    """Passo 20: próximo corte pendente depois de `indice` (volta ao começo se acabar)."""
    for volta in range(1, len(cortes) + 1):
        i = (indice + volta) % len(cortes)
        if cortes[i]["status"] == "pendente":
            return i
    return indice


def executar(video: Path, pasta: Path) -> None:
    caminho = pasta / "cortes.json"
    cortes = ler_json(caminho)
    if not cortes:
        print("Nenhum corte para revisar.")
        return

    caminho_transcricao = pasta / "transcricao.json"
    transcricao = (ler_json(caminho_transcricao)
                   if caminho_transcricao.exists() else {"segmentos": []})

    def ao_trocar(indice):
        return _estados(cortes, indice, transcricao, pasta)

    def _avaliar(indice, status: str):
        corte = cortes[int(indice)]
        corte["status"] = status
        corte["avaliado_em"] = datetime.now().isoformat()
        salvar_json(caminho, cortes)
        # Passo 20: depois de avaliar, vai ao próximo pendente.
        proximo = _proximo_pendente(cortes, int(indice))
        return _estados(cortes, proximo, transcricao, pasta)

    def aprovar(indice):
        return _avaliar(indice, "aprovado")

    def descartar(indice):
        return _avaliar(indice, "descartado")

    def refazer(indice, inicio, fim):
        """Passo 20: aplica Início/Fim, refaz o clipe com cortar_um e atualiza a tela.
        Passo 24: trabalha numa cópia (`novo = dict(corte)`); só copia os valores novos
        para `corte` se `cortar_um` terminar sem erro. Captura também
        `subprocess.CalledProcessError` (ffmpeg falhou)."""
        indice = int(indice)
        corte = cortes[indice]
        novo = dict(corte)
        try:
            novo["inicio"] = float(inicio)
            novo["fim"] = float(fim)
            cortar_um(video, pasta, novo)
        except (TypeError, ValueError, subprocess.CalledProcessError) as erro:
            gr.Warning(f"Clipe não gerado: {erro}")
            return _estados(cortes, indice, transcricao, pasta)
        if (novo["inicio"] != corte["inicio"] or novo["fim"] != corte["fim"]):
            corte["ajustado_manualmente"] = True
        corte.update(novo)
        salvar_json(caminho, cortes)
        gr.Info(f"Clipe do corte {corte['id']} gerado: "
                f"{novo['inicio']:.2f}s até {novo['fim']:.2f}s.")
        return _estados(cortes, indice, transcricao, pasta)

    def gerar_legendas():
        """Passo 20: chama o módulo existente de legendas. Passo 24: avisa o resultado."""
        from clipador import legendas
        try:
            legendas.executar(video, pasta)
        except Exception as erro:
            gr.Warning(f"Legendas não geradas: {erro}")
            return
        gr.Info("Legendas geradas.")

    def gerar_compilado():
        """Passo 20: chama o módulo existente de compilação. Passo 24: avisa o resultado."""
        from clipador import compilar
        try:
            compilar.executar(video, pasta)
        except Exception as erro:
            gr.Warning(f"Compilado não gerado: {erro}")
            return
        gr.Info("Compilado gerado.")

    with gr.Blocks() as demo:
        with gr.Row():
            with gr.Column():
                lista = gr.Dropdown(choices=_rotulos(cortes), value=0, label="Cortes")
                miniatura = gr.Image(value=_miniatura(cortes[0], pasta), label="Miniatura")
                player = gr.Video(value=_video(cortes[0]), label="Clipe")
            with gr.Column():
                info = gr.Textbox(value=_info(cortes[0]), label="Nota e motivo")
                falas = gr.Textbox(value=_falas(cortes[0], transcricao),
                                   label="Falas do trecho", lines=8)
                with gr.Row():
                    campo_inicio = gr.Number(value=cortes[0]["inicio"], label="Início",
                                             precision=2)
                    campo_fim = gr.Number(value=cortes[0]["fim"], label="Fim", precision=2)

        with gr.Row():
            botao_aprovar = gr.Button("Aprovar")
            botao_descartar = gr.Button("Descartar")
            botao_refazer = gr.Button("Refazer clipe")
            botao_legendas = gr.Button("Gerar legendas")
            botao_compilado = gr.Button("Gerar compilado")

        saidas = [lista, miniatura, player, info, falas, campo_inicio, campo_fim]

        lista.change(ao_trocar, inputs=lista, outputs=saidas)
        botao_aprovar.click(aprovar, inputs=lista, outputs=saidas)
        botao_descartar.click(descartar, inputs=lista, outputs=saidas)
        botao_refazer.click(refazer, inputs=[lista, campo_inicio, campo_fim], outputs=saidas)
        botao_legendas.click(gerar_legendas, inputs=None, outputs=None)
        botao_compilado.click(gerar_compilado, inputs=None, outputs=None)

    demo.launch()  # sem share=True


if __name__ == "__main__":
    cli(executar)
