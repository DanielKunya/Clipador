"""Passos 34 e 50: segunda passada nos finalistas — a IA reavalia os melhores
candidatos e grava `nota_final` em `candidatos.json`.

Passo 50: `nota_graca` virou `nota_valor` (o quanto o trecho é bom dentro da
categoria dele) e `nota_final = round(0.6*valor + 0.2*faz_sentido +
0.2*preparacao, 1)`. A categoria do candidato vai na mensagem do usuário.
Os campos antigos (`nota_graca`) continuam em `CAMPOS_SEGUNDA_PASSADA` para
serem apagados/migrados. O campo `nota` original é preservado; `selecionar`
usa `nota_final` quando ele existir."""

from pathlib import Path

import ollama
from pydantic import BaseModel

import config
from clipador import notas as notas_mod
from clipador import selecionar as selecionar_mod
from clipador import samples as samples_mod
from clipador.util import cli, ler_json, salvar_json

PROMPT = """Você avalia trechos de um vídeo já selecionados por outro sistema.
Recebe as falas de um trecho com 30 segundos de contexto antes e depois, em linhas numeradas (L1, L2, ...).
Avalie SOMENTE as linhas que começam com >>. As outras são contexto.
Dê três notas inteiras de 0 a 10:
- valor: o quanto o trecho é bom dentro da categoria dele (o contexto só ajuda a entender);
- faz_sentido: dá para entender e aproveitar o trecho sozinho, sem ver o resto do vídeo?
- preparacao: o trecho tem preparação e desfecho completos (começo, meio e fim)?
Responda somente com as três notas."""

# Passo 49: campos gravados pela segunda passada; apagados no começo de
# `executar` para uma execução anterior não contaminar a atual.
# Passo 50: `nota_graca` (antigo) continua na lista para ser apagado junto.
CAMPOS_SEGUNDA_PASSADA = ("nota_final", "nota_graca", "nota_valor",
                          "nota_faz_sentido", "nota_preparacao", "fora_do_top")


class Resposta(BaseModel):
    # Passo 50: `graca` virou `valor` (bom dentro da categoria do trecho).
    valor: int
    faz_sentido: int
    preparacao: int


def _melhores(candidatos: list[dict], top: int) -> list[int]:
    """Índices dos `top` candidatos com maior `nota` (empates mantêm a ordem)."""
    ordem = sorted(range(len(candidatos)),
                   key=lambda i: candidatos[i]["nota"], reverse=True)
    return ordem[:top]


def _contexto(transcricao: dict, eventos: list[dict] | None,
              inicio: float, fim: float) -> str:
    """Passo 49: falas e eventos (RISADA/GRITO) numa janela de
    CONTEXTO_REAVALIAR segundos antes e depois do trecho, em ordem de tempo e
    linhas numeradas (`L1 texto`, ...). Quem cruza o trecho começa com `>> `;
    o resto é contexto. Segmentos/eventos que cruzam a borda da janela entram;
    o começo nunca passa de 0 e o fim nunca da duração."""
    contexto_inicio = max(0.0, inicio - config.CONTEXTO_REAVALIAR)
    contexto_fim = min(transcricao["duracao"], fim + config.CONTEXTO_REAVALIAR)
    itens = []  # (inicio, fim, tipo_ordenacao, texto); tipo 0 = fala, 1 = evento
    for seg in transcricao["segmentos"]:
        if seg["fim"] > contexto_inicio and seg["inicio"] < contexto_fim:
            itens.append((seg["inicio"], seg["fim"], 0, seg["texto"].strip()))
    for ev in eventos or []:
        if ev["fim"] > contexto_inicio and ev["inicio"] < contexto_fim:
            itens.append((ev["inicio"], ev["fim"], 1, f"*{ev['tipo']}*"))
    itens.sort(key=lambda item: (item[0], item[2]))
    linhas = []
    for numero, (item_inicio, item_fim, _, texto) in enumerate(itens, start=1):
        marca = ">> " if item_fim > inicio and item_inicio < fim else ""
        linhas.append(f"{marca}L{numero} {texto}")
    return "\n".join(linhas)


def _nota_valida(resposta: Resposta) -> bool:
    return all(0 <= nota <= 10
               for nota in (resposta.valor, resposta.faz_sentido, resposta.preparacao))


def _nota_final(resposta: Resposta) -> float:
    """Passo 50: valor pesa mais (0.6); sentido e preparação pesam 0.2 cada."""
    return round(0.6 * resposta.valor + 0.2 * resposta.faz_sentido
                 + 0.2 * resposta.preparacao, 1)


def executar(video: Path, pasta: Path) -> None:
    if not config.SEGUNDA_PASSADA:
        print("Segunda passada desligada (SEGUNDA_PASSADA = False).")
        return

    transcricao = ler_json(pasta / "transcricao.json")
    candidatos = ler_json(pasta / "candidatos.json")
    duracao = transcricao["duracao"]

    # Passo 49: apaga o que a segunda passada gravou em execuções anteriores,
    # para não contaminar esta (a `nota` da primeira passada fica).
    for candidato in candidatos:
        for campo in CAMPOS_SEGUNDA_PASSADA:
            candidato.pop(campo, None)

    # Passo 49: eventos entram no contexto quando existirem (mesmo padrão de
    # `selecionar.executar`).
    caminho_eventos = pasta / "eventos.json"
    eventos = ler_json(caminho_eventos) if caminho_eventos.exists() else None

    # Passo 65: os exemplos da pasta `samples/` entram no prompt do sistema
    # (até 8 de cada tipo, os mais novos, 3000 letras no total).
    # Passo 77: depois deles, os exemplos do humor do usuário (com o motivo
    # escrito, as marcas e a mudança de duração), como em `notas`.
    prompt_sistema = PROMPT
    de_samples = samples_mod.montar_exemplos()
    if de_samples:
        prompt_sistema = prompt_sistema + "\n\n" + de_samples
    exemplos_humor = notas_mod._exemplos_humor(pasta)
    if exemplos_humor:
        prompt_sistema = prompt_sistema + "\n\n" + exemplos_humor

    melhores = _melhores(candidatos,
                         2 * selecionar_mod.limite_de_cortes(duracao))

    # Passo 49: marca quem ficou fora do top; `selecionar` ignora esses quando
    # a segunda passada está ligada.
    top = set(melhores)
    for indice, candidato in enumerate(candidatos):
        candidato["fora_do_top"] = indice not in top

    falhas = 0
    for numero, indice in enumerate(melhores, start=1):
        candidato = candidatos[indice]
        contexto = _contexto(transcricao, eventos, candidato["inicio"],
                             candidato["fim"])
        if not contexto:
            print(f"AVISO: candidato {indice + 1} sem fala no contexto; sem nota_final.")
            falhas += 1
            continue

        # Passo 50: a categoria do candidato vai na mensagem do usuário.
        categoria = candidato.get("categoria", "engracado")
        mensagem = f"Categoria do trecho: {categoria}\n\n{contexto}"

        resposta = None
        for tentativa in range(3):
            try:
                r = ollama.chat(
                    model=config.MODELO_IA,
                    messages=[
                        {"role": "system", "content": prompt_sistema},
                        {"role": "user", "content": mensagem},
                    ],
                    format=Resposta.model_json_schema(),
                    think=False,
                    options={"temperature": 0.2, "num_ctx": 8192},
                )
                candidata = Resposta.model_validate_json(r.message.content)
                if not _nota_valida(candidata):
                    raise ValueError(f"notas fora de 0-10: {candidata.model_dump()}")
                resposta = candidata
                break
            except Exception as erro:
                print(f"Candidato {indice + 1}: tentativa {tentativa + 1} falhou: {erro}")

        if resposta is None:
            print(f"AVISO: candidato {indice + 1} sem resposta válida; mantém só a `nota`.")
            falhas += 1
            continue

        # Passo 34: grava as três notas e a `nota_final`; preserva `nota` e
        # `motivo`. Passo 50: `nota_graca` virou `nota_valor`.
        candidato["nota_valor"] = resposta.valor
        candidato["nota_faz_sentido"] = resposta.faz_sentido
        candidato["nota_preparacao"] = resposta.preparacao
        candidato["nota_final"] = _nota_final(resposta)
        print(f"Candidato {numero}/{len(melhores)} reavaliado: "
              f"valor {resposta.valor}, sentido {resposta.faz_sentido}, "
              f"preparação {resposta.preparacao} -> nota_final {candidato['nota_final']}")

    salvar_json(pasta / "candidatos.json", candidatos)
    print(f"Segunda passada concluída: {len(melhores)} candidatos, "
          f"{falhas} sem nota_final.")

    # Libera a placa (mesmo padrão do Passo 25).
    try:
        ollama.generate(model=config.MODELO_IA, keep_alive=0)
    except Exception:
        pass

    if melhores and falhas == len(melhores):
        raise SystemExit(f"todos os {falhas} candidatos falharam na segunda passada")


if __name__ == "__main__":
    cli(executar)