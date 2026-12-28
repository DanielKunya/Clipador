"""Passos 22, 29 e 50: mede a qualidade das avaliacoes — taxa de aprovacao (so
cortes da IA), momentos perdidos (cortes manuais), percentual que precisou de
ajuste, contagem por motivo de descarte e aprovados/descartados por categoria
(Passo 50)."""

from pathlib import Path

from clipador.util import ler_json


def _contar(cortes: list[dict]) -> dict:
    """Conta aprovados, descartados e pendentes. Passo 29: cortes manuais
    (origem "manual") ficam fora — a taxa mede só os cortes da IA."""
    contagem = {"aprovado": 0, "descartado": 0, "pendente": 0}
    for corte in cortes:
        if corte.get("origem") == "manual":
            continue
        status = corte.get("status")
        if status in contagem:
            contagem[status] += 1
    return contagem


def _contar_por_categoria(cortes: list[dict]) -> dict:
    """Passo 50: aprovados e descartados por categoria (cortes manuais ficam
    fora, como em `_contar`). Cortes antigos sem categoria contam como
    "engracado"."""
    por_categoria: dict = {}
    for corte in cortes:
        if corte.get("origem") == "manual":
            continue
        status = corte.get("status")
        if status not in ("aprovado", "descartado"):
            continue
        categoria = corte.get("categoria", "engracado")
        contagem = por_categoria.setdefault(categoria, {"aprovado": 0,
                                                        "descartado": 0})
        contagem[status] += 1
    return por_categoria


def _momentos_perdidos(cortes: list[dict]) -> int:
    """Passo 29: cortes manuais são momentos que a IA perdeu."""
    return sum(1 for c in cortes if c.get("origem") == "manual")


def _cortes_ia(cortes: list[dict]) -> list[dict]:
    """Passo 29: só os cortes gerados pela IA (sem os manuais)."""
    return [c for c in cortes if c.get("origem") != "manual"]


def _percentual_ajuste(cortes: list[dict]):
    """Passo 29: % dos cortes da IA que precisaram de ajuste de tempo na mão;
    sem cortes da IA = None."""
    ia = _cortes_ia(cortes)
    if not ia:
        return None
    ajustados = sum(1 for c in ia if c.get("ajustado_manualmente"))
    return ajustados / len(ia)


def _motivos_descarte(cortes: list[dict]) -> dict:
    """Passo 29: contagem por motivo_descarte."""
    motivos: dict = {}
    for corte in cortes:
        motivo = corte.get("motivo_descarte")
        if motivo:
            motivos[motivo] = motivos.get(motivo, 0) + 1
    return motivos


def _taxa(aprovados: int, descartados: int):
    """Passo 22: aprovados / (aprovados + descartados); sem avaliacoes = None."""
    total = aprovados + descartados
    if total == 0:
        return None
    return aprovados / total


def _texto_taxa(taxa) -> str:
    return f"{taxa:.0%}" if taxa is not None else "sem avaliacoes"


def _texto_percentual(percentual) -> str:
    return f"{percentual:.0%}" if percentual is not None else "sem cortes"


def _texto_motivos(motivos: dict) -> str:
    if not motivos:
        return "nenhum"
    return ", ".join(f"{m}={q}" for m, q in sorted(motivos.items()))


def _texto_por_categoria(por_categoria: dict) -> str:
    """Passo 50: aprovados/descartados por categoria, no formato
    "engracado 2/1, interessante 0/0" (aprovados/descartados)."""
    if not por_categoria:
        return "nenhuma"
    return ", ".join(f"{categoria} {c['aprovado']}/{c['descartado']}"
                     for categoria, c in sorted(por_categoria.items()))


def _texto_linha(nome: str, contagem: dict, manuais: int, total_ia: int,
                 ajustados: int, motivos: dict, por_categoria: dict) -> str:
    """Passo 29: uma linha de resumo (usada por vídeo e no TOTAL). Passo 50:
    mostra também os aprovados/descartados por categoria."""
    ajuste = ajustados / total_ia if total_ia else None
    taxa = _taxa(contagem["aprovado"], contagem["descartado"])
    return (f"{nome}: "
            f"aprovados={contagem['aprovado']} "
            f"descartados={contagem['descartado']} "
            f"pendentes={contagem['pendente']} "
            f"taxa={_texto_taxa(taxa)} "
            f"manuais={manuais} "
            f"ajuste={_texto_percentual(ajuste)} "
            f"motivos={_texto_motivos(motivos)} "
            f"por_categoria={_texto_por_categoria(por_categoria)}")


def executar() -> None:
    pasta_saida = Path("saida")
    if not pasta_saida.exists():
        print("Pasta saida/ nao encontrada; nada para avaliar.")
        return

    total = {"aprovado": 0, "descartado": 0, "pendente": 0}
    total_manuais = 0
    total_ia = 0
    total_ajustados = 0
    motivos_total: dict = {}
    # Passo 50: aprovados/descartados por categoria somados entre os vídeos.
    por_categoria_total: dict = {}
    encontrou = False
    for caminho in sorted(pasta_saida.glob("*/cortes.json")):
        cortes = ler_json(caminho)
        ia = _cortes_ia(cortes)
        contagem = _contar(cortes)
        manuais = _momentos_perdidos(cortes)
        ajustados = sum(1 for c in ia if c.get("ajustado_manualmente"))
        motivos = _motivos_descarte(cortes)
        por_categoria = _contar_por_categoria(cortes)
        for chave in total:
            total[chave] += contagem[chave]
        total_manuais += manuais
        total_ia += len(ia)
        total_ajustados += ajustados
        for motivo, quantidade in motivos.items():
            motivos_total[motivo] = motivos_total.get(motivo, 0) + quantidade
        for categoria, contagem_categoria in por_categoria.items():
            soma = por_categoria_total.setdefault(
                categoria, {"aprovado": 0, "descartado": 0})
            for chave in ("aprovado", "descartado"):
                soma[chave] += contagem_categoria[chave]
        encontrou = True
        print(_texto_linha(caminho.parent.name, contagem, manuais, len(ia),
                           ajustados, motivos, por_categoria))

    if not encontrou:
        print("Nenhum corte encontrado em saida/*/cortes.json.")
        return

    print(_texto_linha("TOTAL", total, total_manuais, total_ia,
                       total_ajustados, motivos_total, por_categoria_total))


if __name__ == "__main__":
    executar()
