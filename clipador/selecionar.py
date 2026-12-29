"""Passos 5, 18, 23, 31, 34 e 50: escolhe os cortes (sem IA) e salva `cortes.json`.
Passo 50: cada corte copia a `categoria` do candidato (padrão "engracado")."""

from pathlib import Path

import config
from clipador.util import cli, ler_json, salvar_json

# Passo 31: distância máxima (em segundos) para procurar a pausa entre palavras.
DISTANCIA_PAUSA_MAXIMA = 3.0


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


def _pausa_mais_proxima(tempo: float, segmentos: list[dict]):
    """Passo 31: ponto médio da pausa entre palavras mais próxima de `tempo`.
    Pausa é o intervalo entre o fim de uma fala e o começo da seguinte, com
    pelo menos `config.PAUSA_MINIMA` segundos. Só vale pausa a até
    `DISTANCIA_PAUSA_MAXIMA` (3 s) de distância; sem pausa perto, devolve None."""
    melhor = None
    melhor_distancia = DISTANCIA_PAUSA_MAXIMA + 1
    for anterior, proximo in zip(segmentos, segmentos[1:]):
        if proximo["inicio"] - anterior["fim"] < config.PAUSA_MINIMA:
            continue  # intervalo curto demais para ser pausa
        meio = (anterior["fim"] + proximo["inicio"]) / 2
        distancia = abs(tempo - meio)
        if distancia <= DISTANCIA_PAUSA_MAXIMA and distancia < melhor_distancia:
            melhor = meio
            melhor_distancia = distancia
    return melhor


def _extender_risada(fim: float, eventos: list[dict] | None, duracao: float) -> float:
    """Passo 31: se uma RISADA começa antes de `fim` e termina depois, estende
    o corte até o fim dela + `config.RISADA_DEPOIS`, sem passar da duração do
    vídeo. Sem risada atravessando, devolve o `fim` inalterado."""
    if not eventos:
        return fim
    novo_fim = fim
    for ev in eventos:
        if ev["tipo"] == "RISADA" and ev["inicio"] < fim < ev["fim"]:
            novo_fim = max(novo_fim, ev["fim"] + config.RISADA_DEPOIS)
    return min(novo_fim, duracao)


def _nota_efetiva(candidato: dict) -> float:
    """Passo 34: usa `nota_final` quando a segunda passada gravou; senão a `nota`."""
    return candidato.get("nota_final", candidato["nota"])


def limite_de_cortes(duracao: float) -> int:
    """Passo 62: teto de cortes proporcional à duração — `CORTES_POR_HORA` por
    hora, com piso de `MAX_CORTES_MINIMO`. É um teto: a nota mínima continua
    valendo, e o número final pode ser menor."""
    return max(config.MAX_CORTES_MINIMO, int(duracao / 3600 * config.CORTES_POR_HORA))


def _sobreposicao(a: dict, b: dict) -> float:
    return max(0.0, min(a["fim"], b["fim"]) - max(a["inicio"], b["inicio"]))


def _bonus_risada(corte: dict, eventos: list[dict] | None) -> float:
    """Passo 23: bônus fixo quando há RISADA entre o `inicio` do candidato e
    `fim + 3`. GRITO sozinho não dá bônus. Usa os tempos originais do candidato."""
    if not eventos:
        return 0.0
    limite = corte["fim"] + 3
    tem_risada = any(e["tipo"] == "RISADA" and corte["inicio"] <= e["inicio"] <= limite
                     for e in eventos)
    return config.BONUS_RISADA if tem_risada else 0.0


def selecionar(candidatos: list[dict], transcricao: dict, duracao: float,
               eventos: list[dict] | None = None) -> list[dict]:
    """Lógica pura de seleção, testável sem vídeo."""
    segmentos = transcricao["segmentos"]

    # 1. Nota mínima. Passo 18: trabalha com cópias, não altera a lista recebida.
    # Passo 23: o bônus de RISADA entra no filtro e na ordenação; o campo
    # `nota` salvo continua o da IA (o bônus fica em `_bonus`, interno).
    # Passo 34: a nota efetiva é `nota_final` quando existir, senão `nota`.
    # Passo 49: com a segunda passada ligada, quem ficou fora do top
    # (`fora_do_top`) é ignorado — a nota antiga não pode passar na frente.
    filtrados = []
    for c in candidatos:
        if config.SEGUNDA_PASSADA and c.get("fora_do_top"):
            continue
        copia = dict(c)
        copia["_bonus"] = _bonus_risada(c, eventos)
        if _nota_efetiva(copia) + copia["_bonus"] >= config.NOTA_MINIMA:
            filtrados.append(copia)

    # 2 e 3. Folga e ajuste às bordas de fala.
    for corte in filtrados:
        corte["inicio"] = max(0.0, corte["inicio"] - config.FOLGA_ANTES)
        corte["fim"] = min(duracao, corte["fim"] + config.FOLGA_DEPOIS)
        # Passo 31: move para a pausa entre palavras mais próxima (até 3 s).
        pausa = _pausa_mais_proxima(corte["inicio"], segmentos)
        if pausa is not None:
            corte["inicio"] = pausa
        pausa = _pausa_mais_proxima(corte["fim"], segmentos)
        if pausa is not None:
            corte["fim"] = pausa
        corte["inicio"] = _ajustar_borda(corte["inicio"], segmentos, "inicio")
        corte["fim"] = _ajustar_borda(corte["fim"], segmentos, "fim")
        # Passo 31: estende o fim para incluir RISADA que começa antes do
        # corte e termina depois dele.
        corte["fim"] = _extender_risada(corte["fim"], eventos, duracao)
        # Passo 18: garante 0 <= inicio < fim <= duracao; se passar de
        # CORTE_MAXIMO, encurta pelo início (preserva o desfecho).
        corte["inicio"] = max(0.0, min(corte["inicio"], duracao))
        corte["fim"] = max(0.0, min(corte["fim"], duracao))
        if corte["fim"] - corte["inicio"] > config.CORTE_MAXIMO:
            corte["inicio"] = corte["fim"] - config.CORTE_MAXIMO
        if corte["fim"] <= corte["inicio"]:
            corte["inicio"] = None  # marca para remoção

    filtrados = [c for c in filtrados if c["inicio"] is not None]

    # 4. Ordena pela nota efetiva (nota_final/nota da IA + bônus de risada),
    # da maior para a menor. Passo 34: em empate, desempata pela `nota` da
    # primeira passada — a segunda passada pode dar nota_final igual a todos.
    filtrados.sort(key=lambda c: (_nota_efetiva(c) + c["_bonus"], c["nota"]),
                   reverse=True)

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
        # Passo 62: o limite é proporcional à duração (teto, não meta).
        if len(aceitos) >= limite_de_cortes(duracao):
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
            # Passo 50: candidatos antigos sem categoria viram "engracado".
            "categoria": corte.get("categoria", "engracado"),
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

    # Passo 23: usa eventos.json quando existir (para o bônus de RISADA).
    caminho_eventos = pasta / "eventos.json"
    eventos = ler_json(caminho_eventos) if caminho_eventos.exists() else None

    cortes = selecionar(candidatos, transcricao, duracao, eventos)
    salvar_json(pasta / "cortes.json", cortes)

    # Passo 62: mostra o tamanho da disputa — total de candidatos, quantos
    # passam da nota mínima e qual o teto proporcional à duração.
    acima = sum(1 for c in candidatos if _nota_efetiva(c) >= config.NOTA_MINIMA)
    limite = limite_de_cortes(duracao)
    print(f"candidatos: {len(candidatos)}, acima da nota: {acima}, limite: {limite}")

    for corte in cortes:
        print(f"id {corte['id']}: {_hhmmss(corte['inicio'])} - {_hhmmss(corte['fim'])} "
              f"nota {corte['nota']} — {corte['motivo']}")
    print(f"Cortes salvos: {pasta / 'cortes.json'} ({len(cortes)})")


if __name__ == "__main__":
    cli(executar)