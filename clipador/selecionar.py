"""Passos 5 e 18: escolhe os cortes (sem IA) e salva `cortes.json`."""

from pathlib import Path

import config
from clipador.util import cli, ler_json, salvar_json


def _hhmmss(segundos: float) -> str:
    total = int(segundos)
    horas = total // 3600
    minutos = (total % 3600) // 60
    resto = total % 60
    return f"{horas:02d}:{minutos:02d}:{resto:02d}"


def _ajustar_borda(tempo: float, segmentos: list[dict], borda: str) -> float:
    """Se o tempo cair no meio de um segmento de fala, move para o começo (`inicio`)
    ou o fim (`fim`) desse segmento."""
    for seg in segmentos:
        if seg["inicio"] < tempo < seg["fim"]:
            return seg["inicio"] if borda == "inicio" else seg["fim"]
    return tempo


def _sobreposicao(a: dict, b: dict) -> float:
    return max(0.0, min(a["fim"], b["fim"]) - max(a["inicio"], b["inicio"]))


def selecionar(candidatos: list[dict], transcricao: dict, duracao: float) -> list[dict]:
    """Lógica pura de seleção, testável sem vídeo."""
    segmentos = transcricao["segmentos"]

    # 1. Nota mínima. Passo 18: trabalha com cópias, não altera a lista recebida.
    filtrados = [dict(c) for c in candidatos if c["nota"] >= config.NOTA_MINIMA]

    # 2 e 3. Folga e ajuste às bordas de fala.
    for corte in filtrados:
        corte["inicio"] = max(0.0, corte["inicio"] - config.FOLGA_ANTES)
        corte["fim"] = min(duracao, corte["fim"] + config.FOLGA_DEPOIS)
        corte["inicio"] = _ajustar_borda(corte["inicio"], segmentos, "inicio")
        corte["fim"] = _ajustar_borda(corte["fim"], segmentos, "fim")
        # Passo 18: garante 0 <= inicio < fim <= duracao; se passar de
        # CORTE_MAXIMO, encurta pelo início (preserva o desfecho).
        corte["inicio"] = max(0.0, min(corte["inicio"], duracao))
        corte["fim"] = max(0.0, min(corte["fim"], duracao))
        if corte["fim"] - corte["inicio"] > config.CORTE_MAXIMO:
            corte["inicio"] = corte["fim"] - config.CORTE_MAXIMO
        if corte["fim"] <= corte["inicio"]:
            corte["inicio"] = None  # marca para remoção

    filtrados = [c for c in filtrados if c["inicio"] is not None]

    # 4. Ordena por nota, da maior para a menor.
    filtrados.sort(key=lambda c: c["nota"], reverse=True)

    # 5. Aceita só se a sobreposição com todos os já aceitos for <= 0.5 do menor.
    aceitos = []
    for corte in filtrados:
        duracao_novo = corte["fim"] - corte["inicio"]
        conflita = False
        for existente in aceitos:
            sobre = _sobreposicao(corte, existente)
            menor = min(duracao_novo, existente["fim"] - existente["inicio"])
            if menor > 0 and sobre / menor > 0.5:
                conflita = True
                break
        if not conflita:
            aceitos.append(corte)
        if len(aceitos) >= config.MAX_CORTES:
            break

    # 6. Ordena por inicio e numera.
    aceitos.sort(key=lambda c: c["inicio"])
    cortes = []
    for numero, corte in enumerate(aceitos, start=1):
        cortes.append({
            "id": numero,
            "inicio": corte["inicio"],
            "fim": corte["fim"],
            "nota": corte["nota"],
            "motivo": corte["motivo"],
            "status": "pendente",
            "arquivo": None,
            "titulo": None,
            "descricao": None,
            "tags": [],
        })
    return cortes


def executar(video: Path, pasta: Path) -> None:
    transcricao = ler_json(pasta / "transcricao.json")
    candidatos = ler_json(pasta / "candidatos.json")
    duracao = transcricao["duracao"]

    cortes = selecionar(candidatos, transcricao, duracao)
    salvar_json(pasta / "cortes.json", cortes)

    for corte in cortes:
        print(f"id {corte['id']}: {_hhmmss(corte['inicio'])} - {_hhmmss(corte['fim'])} "
              f"nota {corte['nota']} — {corte['motivo']}")
    print(f"Cortes salvos: {pasta / 'cortes.json'} ({len(cortes)})")


if __name__ == "__main__":
    cli(executar)