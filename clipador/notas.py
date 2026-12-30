"""Passos 4, 19, 30, 35, 50 e 52: a IA dá notas para os trechos e salva `candidatos.json`.

Passo 30: as linhas do bloco são numeradas (`L1 texto`, `L2 *RISADA*`) e a IA
devolve `linha_inicio`/`linha_fim` (inteiros); o Python converte para segundos.
O formato de `candidatos.json` NÃO muda.

Passo 35: entra no bloco todo segmento que CRUZA a borda (`seg.fim >
bloco_inicio` e `seg.inicio < bloco_fim`) e os trechos são validados pelos
limites das linhas enviadas, não pelos limites do bloco.

Passo 50: cada candidato ganha a `categoria` ("engracado" ou "interessante").

Passo 76: cada bloco pronto é gravado em `notas_parciais.json` assim que
termina; ao rodar de novo, os prontos são pulados e os falhados são refitos.
A etapa só falha (SystemExit) se MAIS DE 20% dos blocos falharem; abaixo
disso, só avisa com os horários perdidos. `--refazer notas` apaga o arquivo
(deleta o cache em `main.CACHES`)."""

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


def _motivo_escrito(corte: dict) -> str:
    """Passo 77: o motivo que o usuário escreveu (texto livre em
    `motivo_usuario`). Cortes antigos com `motivo_descarte`/`motivo_texto`
    também contam como motivo do usuário."""
    texto = (corte.get("motivo_usuario") or "").strip()
    if texto:
        return texto
    partes = [p.strip() for p in (corte.get("motivo_descarte"),
                                  corte.get("motivo_texto")) if p and p.strip()]
    return ": ".join(partes)


def _mudanca_duracao(corte: dict) -> str:
    """Passo 77: frase para o exemplo quando o usuário mexeu nos tempos —
    'o usuário mudou a duração de 58 s para 31 s'."""
    if "inicio_ia" not in corte or "fim_ia" not in corte:
        return ""
    antiga = corte["fim_ia"] - corte["inicio_ia"]
    nova = corte["fim"] - corte["inicio"]
    if abs(nova - antiga) < 0.5:
        return ""
    return (f"o usuário mudou a duração de {round(antiga)} s "
            f"para {round(nova)} s")


def _linha_exemplo(corte: dict, transcricao: dict | None) -> str:
    """Passo 77: uma linha de exemplo — o motivo da IA, as falas, o motivo
    escrito pelo usuário, as marcas e a mudança de duração, quando existirem."""
    linha = f"- {corte['motivo']} Falas: {_falas_de(corte, transcricao)}"
    motivo = _motivo_escrito(corte)
    if motivo:
        linha += f" | Motivo do usuário: {motivo}"
    marcas = corte.get("marcas") or []
    if marcas:
        linha += f" | Marcas: {', '.join(marcas)}"
    mudanca = _mudanca_duracao(corte)
    if mudanca:
        linha += f" | {mudanca}"
    return linha


def _mais_uteis(pares: list, limite: int = 5) -> list:
    """Passo 77: até `limite` exemplos, priorizando quem TEM motivo escrito;
    sem motivo os mais recentes completam a lista."""
    com_motivo = [par for par in pares if _motivo_escrito(par[0])]
    sem_motivo = [par for par in pares if not _motivo_escrito(par[0])]
    com_motivo = sorted(com_motivo,
                        key=lambda par: par[0].get("avaliado_em", ""))[-limite:]
    faltam = limite - len(com_motivo)
    if faltam > 0:
        sem_motivo = sorted(sem_motivo,
                            key=lambda par: par[0].get("avaliado_em", ""))[-faltam:]
    return com_motivo + sem_motivo


def _exemplos_humor(pasta_atual: Path | None = None) -> str:
    """Passo 14: lê `saida/*/cortes.json` e monta exemplos do humor do usuário.

    Passo 52: o vídeo que está sendo processado (`pasta_atual`) é ignorado e
    os exemplos são separados por categoria ("engracado" e "interessante").
    Passo 77: cada exemplo leva o motivo escrito pelo usuário, as marcas e a
    mudança de duração; exemplos com motivo escrito têm prioridade."""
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
            # Passo 19/77: os mais úteis (quem tem motivo escrito primeiro).
            for corte, transcricao in _mais_uteis(do_tipo):
                partes.append(_linha_exemplo(corte, transcricao))
        if nao_do_tipo:
            partes.append("O usuário NÃO GOSTOU de:")
            for corte, transcricao in _mais_uteis(nao_do_tipo):
                partes.append(_linha_exemplo(corte, transcricao))
    return "\n".join(partes)


def _carregar_parciais(caminho: Path) -> dict:
    """Passo 76: lê `notas_parciais.json`; arquivo ausente ou corrompido vira {}."""
    if not caminho.exists():
        return {}
    try:
        dados = ler_json(caminho)
    except (OSError, ValueError) as erro:
        print(f"AVISO: não consegui ler {caminho}: {erro}")
        return {}
    return dados if isinstance(dados, dict) else {}


def _float_ou_zero(chave: str) -> float:
    try:
        return float(chave)
    except ValueError:
        return 0.0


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

    # Passo 76: blocos já prontos ficam em `notas_parciais.json`; ao rodar de
    # novo, os prontos são pulados e os falhados são refitos.
    caminho_parciais = pasta / "notas_parciais.json"
    parciais = _carregar_parciais(caminho_parciais)

    blocos = _montar_blocos(transcricao["duracao"])
    total = len(blocos)
    for numero, (bloco_inicio, bloco_fim) in enumerate(blocos, start=1):
        # Passo 76: imprime "bloco 12 de 100".
        chave = str(bloco_inicio)
        if chave in parciais and not parciais[chave].get("falhou"):
            print(f"bloco {numero} de {total} já está pronto — pulando")
            continue
        print(f"bloco {numero} de {total}")
        linhas, times = _linhas_do_bloco(transcricao, eventos, bloco_inicio, bloco_fim)
        if not linhas:
            # Bloco sem fala: também fica registrado como pronto.
            parciais[chave] = {"inicio": bloco_inicio, "fim": bloco_fim,
                               "falhou": False, "trechos": []}
            salvar_json(caminho_parciais, parciais)
            continue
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
            # Passo 25/76: bloco falhado fica marcado; na próxima execução é
            # refito, e no fim só derruba a etapa se passarem de 20%.
            parciais[chave] = {"inicio": bloco_inicio, "fim": bloco_fim,
                               "falhou": True, "trechos": []}
            salvar_json(caminho_parciais, parciais)
            print(f"AVISO: bloco {bloco_inicio:.0f}s-{bloco_fim:.0f}s falhou "
                  f"(resposta inválida).")
            continue

        trechos = []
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
                trechos.append({"inicio": inicio, "fim": fim,
                                "nota": trecho.nota, "motivo": trecho.motivo,
                                "categoria": trecho.categoria})
            else:
                print(f"Trecho inválido descartado: {trecho.model_dump()} "
                      f"(convertido para {inicio:.1f}-{fim:.1f})")
        # Passo 76: grava o bloco assim que termina.
        parciais[chave] = {"inicio": bloco_inicio, "fim": bloco_fim,
                           "falhou": False, "trechos": trechos}
        salvar_json(caminho_parciais, parciais)

    # Passo 76: junta os blocos na ordem do vídeo (chaves = inícios em segundos).
    candidatos = []
    falhados = []
    for numero, (bloco_inicio, bloco_fim) in enumerate(blocos, start=1):
        item = parciais.get(str(bloco_inicio))
        if item is None:
            continue  # não deveria acontecer: todo bloco foi gravado acima
        if item.get("falhou"):
            falhados.append((item.get("inicio", bloco_inicio),
                             item.get("fim", bloco_fim)))
            continue
        candidatos.extend(item.get("trechos", []))

    salvar_json(pasta / "candidatos.json", candidatos)
    print(f"Candidatos salvos: {pasta / 'candidatos.json'} ({len(candidatos)})")

    # Libera a placa (Passo 25: mesmo quando há blocos falhados, sem esconder o erro).
    try:
        ollama.generate(model=config.MODELO_IA, keep_alive=0)
    except Exception:
        pass

    # Passo 76: a etapa só FALHA se mais de 20% dos blocos falharem; abaixo
    # disso, apenas avisa com os horários perdidos.
    if falhados:
        horarios = ", ".join(f"{i:.0f}s-{f:.0f}s" for i, f in falhados)
        if total and len(falhados) / total > 0.20:
            raise SystemExit(f"{len(falhados)} de {total} blocos falharam "
                             f"(mais de 20%): {horarios}")
        print(f"AVISO: {len(falhados)} de {total} blocos falharam — "
              f"horários perdidos: {horarios}")


if __name__ == "__main__":
    cli(executar)