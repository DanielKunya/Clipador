"""Passos 8, 19, 20, 24, 29 e 36: tela de revisão completa dos cortes com Gradio.
Salva status e tempos em cortes.json na hora."""

import re
import subprocess
from datetime import datetime
from pathlib import Path

import gradio as gr

from clipador.cortar import cortar_um
from clipador.util import cli, ler_json, salvar_json

# Passo 29: motivos registrados no `motivo_descarte` ao descartar.
MOTIVOS_DESCARTE = ["sem graça", "começa tarde", "termina cedo",
                    "longo demais", "repetido", "outro"]

# Passo 36: linha de fala no formato "[1.5s -> 3.0s] texto".
LINHA_FALA = re.compile(r"^\[(\d+(?:\.\d+)?)s\s*->\s*(\d+(?:\.\d+)?)s\]\s?(.*)$")


def _segmentos_do_corte(corte: dict, transcricao: dict) -> list[dict]:
    """Passo 36: segmentos que o trecho cobre, na ordem da transcrição. Usado
    pelas falas exibidas e pela correção de texto."""
    return [seg for seg in transcricao.get("segmentos", [])
            if seg["fim"] > corte["inicio"] and seg["inicio"] < corte["fim"]]


def _parsear_linha(linha: str):
    """Passo 36: lê uma linha "[1.5s -> 3.0s] texto" e devolve
    (inicio, fim, texto) ou None se não estiver no formato."""
    m = LINHA_FALA.match(linha.strip())
    if not m:
        return None
    return float(m.group(1)), float(m.group(2)), m.group(3)


def _redistribuir_palavras(seg: dict) -> None:
    """Passo 36: recria as palavras do segmento a partir do texto corrigido,
    distribuindo o tempo do segmento proporcionalmente ao tamanho de cada
    palavra (com o espaço depois dela). Assim o destaque palavra a palavra das
    legendas continua funcionando depois da correção."""
    palavras = seg["texto"].strip().split()
    if not palavras:
        seg["palavras"] = []
        return
    duracao = max(0.0, seg["fim"] - seg["inicio"])
    pesos = [len(p) + 1 for p in palavras]
    total = sum(pesos)
    atual = seg["inicio"]
    novas = []
    for p, peso in zip(palavras, pesos):
        fim = min(atual + duracao * peso / total, seg["fim"])
        novas.append({"inicio": round(atual, 2), "fim": round(fim, 2),
                      "palavra": " " + p})
        atual = fim
    novas[-1]["fim"] = seg["fim"]
    seg["palavras"] = novas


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
    """Passo 20: falas do trecho com os tempos (segundos do vídeo). Passo 36:
    o texto pode ser corrigido aqui e salvo com "Salvar texto"."""
    linhas = [f"[{seg['inicio']:.1f}s -> {seg['fim']:.1f}s] {seg['texto'].strip()}"
              for seg in _segmentos_do_corte(corte, transcricao)]
    return "\n".join(linhas) if linhas else "(sem falas no trecho)"


def _miniatura(corte: dict, pasta: Path):
    """Passo 20: caminho da miniatura do corte, se ela existir."""
    caminho = pasta / "clipes" / f"corte_{corte['id']:03d}.jpg"
    return str(caminho) if caminho.exists() else None


def _video(corte: dict):
    arquivo = corte.get("arquivo")
    return arquivo if arquivo and Path(arquivo).exists() else None


def _corte_manual(proximo_id: int, inicio: float, fim: float, motivo: str) -> dict:
    """Passo 29: monta o corte que a IA perdeu. Origem "manual", já aprovado
    com nota 10 (quem mandou bem foi o usuário, não a IA)."""
    return {
        "id": proximo_id,
        "inicio": inicio,
        "fim": fim,
        "nota": 10,
        "motivo": motivo,
        "status": "aprovado",
        "origem": "manual",
        "arquivo": None,
        "titulo": None,
        "descricao": None,
        "tags": [],
        "avaliado_em": datetime.now().isoformat(),
    }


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

    def _avaliar(indice, status: str, motivo_descarte=None):
        corte = cortes[int(indice)]
        corte["status"] = status
        corte["avaliado_em"] = datetime.now().isoformat()
        if motivo_descarte is not None:
            # Passo 29: grava por que o corte foi descartado.
            corte["motivo_descarte"] = motivo_descarte
        salvar_json(caminho, cortes)
        # Passo 20: depois de avaliar, vai ao próximo pendente.
        proximo = _proximo_pendente(cortes, int(indice))
        return _estados(cortes, proximo, transcricao, pasta)

    def aprovar(indice):
        return _avaliar(indice, "aprovado")

    def descartar(indice, motivo):
        # Passo 29: o motivo vem do dropdown "Motivo do descarte".
        return _avaliar(indice, "descartado", motivo)

    def adicionar_manual(indice, inicio, fim, motivo):
        """Passo 29: adiciona um corte que a IA perdeu. Grava origem "manual",
        status "aprovado" e nota 10 em cortes.json na hora."""
        indice = int(indice)
        try:
            inicio = float(inicio)
            fim = float(fim)
        except (TypeError, ValueError):
            gr.Warning("Manual: informe Início e Fim como números.")
            return _estados(cortes, indice, transcricao, pasta)
        if not 0 <= inicio < fim:
            gr.Warning(f"Manual: tempos inválidos "
                       f"(início={inicio}, fim={fim}; precisa 0 <= Início < Fim).")
            return _estados(cortes, indice, transcricao, pasta)
        proximo_id = max((c["id"] for c in cortes), default=0) + 1
        cortes.append(_corte_manual(proximo_id, inicio, fim, motivo or "(manual)"))
        salvar_json(caminho, cortes)
        gr.Info(f"Corte manual {proximo_id} adicionado: "
                f"{inicio:.2f}s até {fim:.2f}s.")
        return _estados(cortes, len(cortes) - 1, transcricao, pasta)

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

    def salvar_texto(indice, texto_editado):
        """Passo 36: permite corrigir o texto das falas na tela de revisão
        antes de gerar as legendas. Cada linha "[Xs -> Ys] texto" volta para o
        segmento correspondente em transcricao.json; se o texto mudou, as
        palavras do segmento são recriadas com o tempo distribuído
        proporcionalmente ao tamanho."""
        indice = int(indice)
        corte = cortes[indice]
        segmentos = _segmentos_do_corte(corte, transcricao)
        if not segmentos:
            gr.Warning("Sem falas neste trecho para corrigir.")
            return _estados(cortes, indice, transcricao, pasta)
        linhas = [l for l in texto_editado.splitlines() if l.strip()]
        if len(linhas) != len(segmentos):
            gr.Warning(f"Esperava {len(segmentos)} linha(s) de fala "
                       f"(uma por segmento), recebi {len(linhas)}.")
            return _estados(cortes, indice, transcricao, pasta)
        alterados = 0
        for seg, linha in zip(segmentos, linhas):
            parse = _parsear_linha(linha)
            if parse is None:
                gr.Warning(f"Linha fora do formato [Xs -> Ys] texto: {linha!r}")
                return _estados(cortes, indice, transcricao, pasta)
            novo_texto = parse[2]
            if novo_texto != seg["texto"].strip():
                seg["texto"] = novo_texto
                _redistribuir_palavras(seg)
                alterados += 1
        if alterados:
            salvar_json(caminho_transcricao, transcricao)
            gr.Info(f"Texto corrigido em {alterados} segmento(s). "
                    f"Legendas usam o texto novo.")
        else:
            gr.Info("Nenhuma alteração no texto.")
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
                                   label="Falas do trecho (edite e clique em Salvar texto)",
                                   lines=8)
                with gr.Row():
                    campo_inicio = gr.Number(value=cortes[0]["inicio"], label="Início",
                                             precision=2)
                    campo_fim = gr.Number(value=cortes[0]["fim"], label="Fim", precision=2)
                # Passo 29: campos do corte manual (o que a IA deixou passar).
                with gr.Row():
                    campo_manual_inicio = gr.Number(value=None, label="Manual: Início",
                                                    precision=2)
                    campo_manual_fim = gr.Number(value=None, label="Manual: Fim",
                                                 precision=2)
                    campo_manual_motivo = gr.Textbox(value="", label="Manual: motivo")

        with gr.Row():
            botao_aprovar = gr.Button("Aprovar")
            # Passo 29: motivo exigido (ou escolhido) ao descartar.
            motivo_descarte = gr.Dropdown(choices=MOTIVOS_DESCARTE, value=None,
                                          label="Motivo do descarte")
            botao_descartar = gr.Button("Descartar")
            botao_refazer = gr.Button("Refazer clipe")
            botao_manual = gr.Button("Adicionar corte manual")
            botao_salvar_texto = gr.Button("Salvar texto")
            botao_legendas = gr.Button("Gerar legendas")
            botao_compilado = gr.Button("Gerar compilado")

        saidas = [lista, miniatura, player, info, falas, campo_inicio, campo_fim]

        lista.change(ao_trocar, inputs=lista, outputs=saidas)
        botao_aprovar.click(aprovar, inputs=lista, outputs=saidas)
        botao_descartar.click(descartar, inputs=[lista, motivo_descarte], outputs=saidas)
        botao_refazer.click(refazer, inputs=[lista, campo_inicio, campo_fim], outputs=saidas)
        botao_manual.click(adicionar_manual,
                           inputs=[lista, campo_manual_inicio, campo_manual_fim,
                                   campo_manual_motivo], outputs=saidas)
        # Passo 36: corrige o texto das falas antes de gerar as legendas.
        botao_salvar_texto.click(salvar_texto, inputs=[lista, falas], outputs=saidas)
        botao_legendas.click(gerar_legendas, inputs=None, outputs=None)
        botao_compilado.click(gerar_compilado, inputs=None, outputs=None)

    demo.launch()  # sem share=True


if __name__ == "__main__":
    cli(executar)
