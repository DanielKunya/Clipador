"""Passos 4, 19, 30, 35, 50 e 52: a IA dá notas para os trechos e salva `candidatos.json`.

Passo 30: as linhas do bloco são numeradas (`L1 texto`, `L2 *RISADA*`) e a IA
devolve `linha_inicio`/`linha_fim` (inteiros); o Python converte para segundos.
O formato de `candidatos.json` NÃO muda.

Passo 35: entra no bloco todo segmento que CRUZA a borda (`seg.fim >
bloco_inicio` e `seg.inicio < bloco_fim`) e os trechos são validados pelos
limites das linhas enviadas, não pelos limites do bloco.

Passo 50: cada candidato ganha a `categoria` ("engracado" ou "interessante")."""

from pathlib import Path
from typing import Literal

import ollama
from pydantic import BaseModel

import config
from clipador import samples as samples_mod
from clipador.util import cli, ler_json, salvar_json

PROMPT = """Você seleciona os melhores momentos de uma live para virar vídeo curto. Cada linha começa com o seu número: L1, L2, L3, ...
Existem dois tipos de momento, e os dois valem igual:
- engracado: reações exageradas, erros e sustos, zoeira entre pessoas, respostas absurdas, *RISADA* e *GRITO*.
- interessante: dica útil, história com começo e fim, opinião forte que gera conversa, revelação, emoção, discussão.
Cada trecho deve incluir a preparação e o desfecho e durar entre 10 e 60 segundos.
Responda com linha_inicio e linha_fim (os números das linhas L<n>), categoria, nota e motivo.
Use somente linhas que existem no bloco.
Nota, dentro do tipo do trecho: 0-3 não prende, 4-5 fraco, 6-7 bom, 8-10 excelente.
Se não houver momento de nenhum dos dois tipos, devolva a lista vazia. O motivo deve ter no máximo 15 palavras."""


class Trecho(BaseModel):
    # Passo 30: a IA escolhe linhas numeradas (L1, L2, ...), não segundos.
    linha_inicio: int
    linha_fim: int
    nota: int
    motivo: str
    # Passo 50: engracado (reações, erros, zoeira) ou interessante (dicas,
    # histórias, opiniões).
    categoria: Literal["engracado", "interessante"] = "engracado"


class Resposta(BaseModel):
    trechos: list[Trecho]


def _montar_blocos(duracao: float) -> list[tuple[float, float]]:
    """Blocos de BLOCO_SEGUNDOS, cada um começando BLOCO_SEGUNDOS - SOBREPOSICAO_SEGUNDOS
    depois do anterior."""
    passo = config.BLOCO_SEGUNDOS - config.SOBREPOSICAO_SEGUNDOS
    blocos = []
    inicio = 0.0
    while inicio < duracao:
        fim = inicio + config.BLOCO_SEGUNDOS
        blocos.append((inicio, fim))
        inicio += passo
    return blocos


def _linhas_do_bloco(transcricao, eventos, bloco_inicio, bloco_fim):
    """Passo 30: linhas do bloco numeradas por ordem de tempo: `L1 texto`,
    `L2 *RISADA*`, ... Retorna `(linhas, times)`: `linhas` é a lista de strings
    numeradas enviada à IA; `times[i]` é o par `(inicio, fim)` em segundos da
    linha `L{i+1}`. Passo 56: eventos que cruzam a borda do bloco também entram.
    """
    itens = []
    for seg in transcricao["segmentos"]:
        # Passo 35: segmentos que cruzam a borda do bloco também entram.
        if seg["fim"] > bloco_inicio and seg["inicio"] < bloco_fim:
            itens.append((seg["inicio"], seg["fim"], seg["texto"].strip()))
    for ev in eventos:
        # Passo 56: eventos que cruzam a borda do bloco também entram
        # (mesmo critério dos segmentos, acima).
        if ev["fim"] > bloco_inicio and ev["inicio"] < bloco_fim:
            itens.append((ev["inicio"], ev["fim"], f"*{ev['tipo']}*"))
    itens.sort(key=lambda item: item[0])
    linhas, times = [], []
    for numero, (inicio, fim, texto) in enumerate(itens, start=1):
        linhas.append(f"L{numero} {texto}")
        times.append((inicio, fim))
    return linhas, times


def _converter_linhas(trecho: Trecho, times: list[tuple[float, float]]):
    """Passo 30: converte `linha_inicio`/`linha_fim` (inteiros, base 1) para os
    segundos reais das linhas. Devolve `None` se o número estiver fora do
    intervalo ou se a ordem estiver trocada — esses trechos são descartados."""
    total = len(times)
    if not 1 <= trecho.linha_inicio <= total:
        return None
    if not 1 <= trecho.linha_fim <= total:
        return None
    if trecho.linha_inicio > trecho.linha_fim:
        return None
    inicio = times[trecho.linha_inicio - 1][0]
    fim = times[trecho.linha_fim - 1][1]
    return inicio, fim


def _validar(inicio: float, fim: float, nota: int,
             limite_inicio: float, limite_fim: float) -> bool:
    """Passo 35: `limite_inicio`/`limite_fim` são os limites das linhas
    ENVIADAS à IA (podem ultrapassar o bloco, pois segmento cruza a borda)."""
    duracao = fim - inicio
    if fim <= inicio:
        return False
    if inicio < limite_inicio or fim > limite_fim:
        return False
    if duracao < 5 or duracao > 90:
        return False
    if nota < 0 or nota > 10:
        return False
    return True


def _falas_de(corte: dict, transcricao: dict | None) -> str:
    """Até 200 caracteres das falas do corte, para o exemplo."""
    if not transcricao:
        return ""
    falas = [
        seg["texto"].strip()
        for seg in transcricao["segmentos"]
        if seg["inicio"] >= corte["inicio"] and seg["fim"] <= corte["fim"] + 0.01
    ]
    texto = " ".join(falas).replace("\n", " ")
    return texto[:200]


def _exemplos_humor(pasta_atual: Path | None = None) -> str:
    """Passo 14: lê `saida/*/cortes.json` e monta exemplos do humor do usuário.

    Passo 52: o vídeo que está sendo processado (`pasta_atual`) é ignorado e
    os exemplos são separados por categoria ("engracado" e "interessante")."""
    aprovados, descartados = [], []
    for caminho in sorted(Path("saida").glob("*/cortes.json")):
        # Passo 52: não usa os cortes do próprio vídeo que está sendo processado.
        if pasta_atual is not None:
            try:
                if caminho.parent.resolve() == Path(pasta_atual).resolve():
                    continue
            except OSError:
                pass
        caminho_transcricao = caminho.parent / "transcricao.json"
        transcricao = ler_json(caminho_transcricao) if caminho_transcricao.exists() else None
        try:
            for corte in ler_json(caminho):
                if corte.get("status") == "aprovado":
                    aprovados.append((corte.get("categoria", "engracado"), corte, transcricao))
                elif corte.get("status") == "descartado":
                    descartados.append((corte.get("categoria", "engracado"), corte, transcricao))
        except Exception as erro:
            print(f"AVISO: não consegui ler {caminho}: {erro}")
    if not aprovados and not descartados:
        return ""

    partes = []
    # Passo 52: um bloco por categoria, sem misturar engracado e interessante.
    for categoria in ("engracado", "interessante"):
        do_tipo = [(corte, transcricao)
                   for (cat, corte, transcricao) in aprovados if cat == categoria]
        nao_do_tipo = [(corte, transcricao)
                       for (cat, corte, transcricao) in descartados if cat == categoria]
        if not do_tipo and not nao_do_tipo:
            continue
        partes.append(f"Exemplos de trechos {categoria}:")
        if do_tipo:
            partes.append("O usuário GOSTOU de:")
            # Passo 19: os 5 mais recentes de cada tipo (sem avaliado_em, vem primeiro).
            recentes = sorted(do_tipo, key=lambda par: par[0].get("avaliado_em", ""))[-5:]
            for corte, transcricao in recentes:
                falas = _falas_de(corte, transcricao)
                partes.append(f"- {corte['motivo']} Falas: {falas}")
        if nao_do_tipo:
            partes.append("O usuário NÃO GOSTOU de:")
            recentes = sorted(nao_do_tipo, key=lambda par: par[0].get("avaliado_em", ""))[-5:]
            for corte, transcricao in recentes:
                falas = _falas_de(corte, transcricao)
                partes.append(f"- {corte['motivo']} Falas: {falas}")
    return "\n".join(partes)


def executar(video: Path, pasta: Path) -> None:
    transcricao = ler_json(pasta / "transcricao.json")
    caminho_eventos = pasta / "eventos.json"
    eventos = ler_json(caminho_eventos) if caminho_eventos.exists() else []

    # Passo 14: acrescenta os exemplos do humor do usuário ao prompt, se existirem.
    # Passo 52: ignora a pasta do próprio vídeo que está sendo processado.
    # Passo 65: antes deles, os exemplos da pasta `samples/` (o gosto ensinado
    # com clipes prontos), até 8 de cada tipo e 3000 letras no total.
    prompt = PROMPT
    de_samples = samples_mod.montar_exemplos()
    if de_samples:
        prompt = prompt + "\n" + de_samples
    exemplos = _exemplos_humor(pasta)
    if exemplos:
        prompt = prompt + "\n" + exemplos

    candidatos = []
    blocos_falhados = 0
    for bloco_inicio, bloco_fim in _montar_blocos(transcricao["duracao"]):
        linhas, times = _linhas_do_bloco(transcricao, eventos, bloco_inicio, bloco_fim)
        if not linhas:
            continue  # bloco sem fala
        bloco = "\n".join(linhas)

        resposta = None
        for tentativa in range(3):
            try:
                r = ollama.chat(
                    model=config.MODELO_IA,
                    messages=[
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": bloco},
                    ],
                    format=Resposta.model_json_schema(),
                    think=False,
                    options={"temperature": 0.2, "num_ctx": 8192},
                )
                resposta = Resposta.model_validate_json(r.message.content)
                break
            except Exception as erro:
                print(f"Bloco {bloco_inicio:.0f}s: tentativa {tentativa + 1} falhou: {erro}")

        if resposta is None:
            # Passo 25: conta o bloco falhado para avisar no fim.
            blocos_falhados += 1
            print(f"AVISO: pulando bloco {bloco_inicio:.0f}s-{bloco_fim:.0f}s (resposta inválida).")
            continue

        for trecho in resposta.trechos:
            # Passo 30: converte as linhas escolhidas para segundos; descarta
            # números fora do intervalo.
            convertido = _converter_linhas(trecho, times)
            if convertido is None:
                print(f"Trecho inválido descartado (linha fora do intervalo): "
                      f"{trecho.model_dump()}")
                continue
            inicio, fim = convertido
            # Passo 35: valida pelos limites das linhas ENVIADAS (times), que
            # podem ultrapassar o bloco porque segmentos cruzam a borda.
            if _validar(inicio, fim, trecho.nota, times[0][0], times[-1][1]):
                # Passo 30: o formato de candidatos.json NÃO muda.
                # Passo 50: categoria acompanha o candidato.
                candidatos.append({"inicio": inicio, "fim": fim,
                                   "nota": trecho.nota, "motivo": trecho.motivo,
                                   "categoria": trecho.categoria})
            else:
                print(f"Trecho inválido descartado: {trecho.model_dump()} "
                      f"(convertido para {inicio:.1f}-{fim:.1f})")

    salvar_json(pasta / "candidatos.json", candidatos)
    print(f"Candidatos salvos: {pasta / 'candidatos.json'} ({len(candidatos)})")

    # Libera a placa (Passo 25: mesmo quando há blocos falhados, sem esconder o erro).
    try:
        ollama.generate(model=config.MODELO_IA, keep_alive=0)
    except Exception:
        pass

    # Passo 25: se algum bloco falhou, termina com erro para a etapa não parecer sucesso.
    if blocos_falhados:
        raise SystemExit(f"{blocos_falhados} blocos falharam")


if __name__ == "__main__":
    cli(executar)