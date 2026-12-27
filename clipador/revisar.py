"""Passos 8 e 19: tela de revisão dos cortes com Gradio. Salva status em cortes.json na hora."""

from datetime import datetime
from pathlib import Path

import gradio as gr

from clipador.util import cli, ler_json, salvar_json


def _rotulos(cortes: list[dict]) -> list[tuple[str, int]]:
    """Rótulo legível para cada corte, com o índice como valor."""
    return [(f"{c['id']}: {c['status']}", i) for i, c in enumerate(cortes)]


def _info(corte: dict) -> str:
    return f"Nota: {corte['nota']} — {corte['motivo']} (status: {corte['status']})"


def _atualizar(cortes: list[dict], indice):
    """Devolve o estado da tela para o corte `indice`."""
    indice = int(indice)
    corte = cortes[indice]
    arquivo = corte.get("arquivo")
    video = arquivo if arquivo and Path(arquivo).exists() else None
    return (gr.Dropdown(choices=_rotulos(cortes), value=indice, label="Cortes"),
            gr.Video(value=video, label="Clipe"),
            gr.Textbox(value=_info(corte), label="Nota e motivo"))


def executar(video: Path, pasta: Path) -> None:
    caminho = pasta / "cortes.json"
    cortes = ler_json(caminho)
    if not cortes:
        print("Nenhum corte para revisar.")
        return

    def aprovar(indice):
        corte = cortes[int(indice)]
        corte["status"] = "aprovado"
        corte["avaliado_em"] = datetime.now().isoformat()
        salvar_json(caminho, cortes)
        return _atualizar(cortes, indice)

    def descartar(indice):
        corte = cortes[int(indice)]
        corte["status"] = "descartado"
        corte["avaliado_em"] = datetime.now().isoformat()
        salvar_json(caminho, cortes)
        return _atualizar(cortes, indice)

    def ao_trocar(indice):
        return _atualizar(cortes, indice)

    with gr.Blocks() as demo:
        dropdown = gr.Dropdown(choices=_rotulos(cortes), value=0, label="Cortes")
        player = gr.Video(value=_video_inicial(cortes), label="Clipe")
        info = gr.Textbox(value=_info(cortes[0]), label="Nota e motivo")
        botao_aprovar = gr.Button("Aprovar")
        botao_descartar = gr.Button("Descartar")

        dropdown.change(ao_trocar, inputs=dropdown, outputs=[dropdown, player, info])
        botao_aprovar.click(aprovar, inputs=dropdown, outputs=[dropdown, player, info])
        botao_descartar.click(descartar, inputs=dropdown, outputs=[dropdown, player, info])

    demo.launch()  # sem share=True


def _video_inicial(cortes: list[dict]):
    arquivo = cortes[0].get("arquivo")
    return arquivo if arquivo and Path(arquivo).exists() else None


if __name__ == "__main__":
    cli(executar)