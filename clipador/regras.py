"""Passo 75: regras compartilhadas entre a revisão Gradio (`revisar.py`) e o
servidor da interface nova (`servidor.py`) — as duas telas precisam gravar os
mesmos JSON com as mesmas regras. Quando `revisar.py` for apagado (depois que
o usuário confirmar que a janela nova está boa), o servidor continua usando
este módulo sem mudança."""

# Passo 44: tolerância na comparação de tempos do "Refazer clipe" — só mudou
# se `abs(novo - antigo) > 0.05` (o arredondamento da tela não conta ajuste).
TOLERANCIA_TEMPO = 0.05

# Passo 29: motivos registrados no `motivo_descarte` ao descartar.
# Passo 50: "desinteressante" entrou (mantendo "sem graça").
MOTIVOS_DESCARTE = ["sem graça", "desinteressante", "começa tarde",
                    "termina cedo", "longo demais", "repetido", "outro"]


def mudou_tempos(corte: dict, inicio: float, fim: float) -> bool:
    """Passo 44: os tempos mudaram de verdade (fora da tolerância)?"""
    return (abs(inicio - corte["inicio"]) > TOLERANCIA_TEMPO
            or abs(fim - corte["fim"]) > TOLERANCIA_TEMPO)


def redistribuir_palavras(seg: dict) -> None:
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
