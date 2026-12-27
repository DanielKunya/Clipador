"""Passo 22: mede a qualidade das avaliacoes — taxa de aprovacao por video e no total."""

from pathlib import Path

from clipador.util import ler_json


def _contar(cortes: list[dict]) -> dict:
    """Conta aprovados, descartados e pendentes."""
    contagem = {"aprovado": 0, "descartado": 0, "pendente": 0}
    for corte in cortes:
        status = corte.get("status")
        if status in contagem:
            contagem[status] += 1
    return contagem


def _taxa(aprovados: int, descartados: int):
    """Passo 22: aprovados / (aprovados + descartados); sem avaliacoes = None."""
    total = aprovados + descartados
    if total == 0:
        return None
    return aprovados / total


def _texto_taxa(taxa) -> str:
    return f"{taxa:.0%}" if taxa is not None else "sem avaliacoes"


def executar() -> None:
    pasta_saida = Path("saida")
    if not pasta_saida.exists():
        print("Pasta saida/ nao encontrada; nada para avaliar.")
        return

    total = {"aprovado": 0, "descartado": 0, "pendente": 0}
    encontrou = False
    for caminho in sorted(pasta_saida.glob("*/cortes.json")):
        cortes = ler_json(caminho)
        contagem = _contar(cortes)
        for chave in total:
            total[chave] += contagem[chave]
        encontrou = True
        print(f"{caminho.parent.name}: "
              f"aprovados={contagem['aprovado']} "
              f"descartados={contagem['descartado']} "
              f"pendentes={contagem['pendente']} "
              f"taxa={_texto_taxa(_taxa(contagem['aprovado'], contagem['descartado']))}")

    if not encontrou:
        print("Nenhum corte encontrado em saida/*/cortes.json.")
        return

    print(f"TOTAL: "
          f"aprovados={total['aprovado']} "
          f"descartados={total['descartado']} "
          f"pendentes={total['pendente']} "
          f"taxa={_texto_taxa(_taxa(total['aprovado'], total['descartado']))}")


if __name__ == "__main__":
    executar()
