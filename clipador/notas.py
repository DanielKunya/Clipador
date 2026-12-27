"""Passos 4 e 19: a IA dá notas para os trechos e salva `candidatos.json`."""

from pathlib import Path

import ollama
from pydantic import BaseModel

import config
from clipador.util import cli, ler_json, salvar_json

PROMPT = """Você seleciona momentos engraçados de um vídeo. Cada linha tem [inicio-fim] em segundos.
Procure: reações exageradas, quedas e erros inesperados, zoeira entre pessoas, respostas absurdas, *RISADA* e *GRITO*.
Cada trecho deve incluir a preparação e o desfecho e durar entre 10 e 60 segundos.
Use somente tempos que aparecem nas linhas.
Nota: 0-3 sem graça, 4-5 fraco, 6-7 bom, 8-10 muito engraçado.
Se nada for engraçado, devolva a lista vazia. O motivo deve ter no máximo 15 palavras."""


class Trecho(BaseModel):
    inicio: float
    fim: float
    nota: int
    motivo: str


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


def _linhas_do_bloco(transcricao, eventos, bloco_inicio, bloco_fim) -> list[str]:
    """Linhas `[inicio-fim] texto` e `*EVENTO*` intercaladas por ordem de tempo."""
    itens = []
    for seg in transcricao["segmentos"]:
        if seg["inicio"] >= bloco_inicio and seg["inicio"] < bloco_fim:
            itens.append((seg["inicio"], f"[{seg['inicio']:.1f}-{seg['fim']:.1f}] {seg['texto'].strip()}"))
    for ev in eventos:
        if ev["inicio"] >= bloco_inicio and ev["inicio"] < bloco_fim:
            itens.append((ev["inicio"], f"[{ev['inicio']:.1f}-{ev['fim']:.1f}] *{ev['tipo']}*"))
    itens.sort(key=lambda par: par[0])
    return [texto for _, texto in itens]


def _validar(trecho: Trecho, bloco_inicio: float, bloco_fim: float) -> bool:
    duracao = trecho.fim - trecho.inicio
    if trecho.fim <= trecho.inicio:
        return False
    if trecho.inicio < bloco_inicio or trecho.fim > bloco_fim:
        return False
    if duracao < 5 or duracao > 90:
        return False
    if trecho.nota < 0 or trecho.nota > 10:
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


def _exemplos_humor() -> str:
    """Passo 14: lê `saida/*/cortes.json` e monta exemplos do humor do usuário."""
    aprovados, descartados = [], []
    for caminho in sorted(Path("saida").glob("*/cortes.json")):
        caminho_transcricao = caminho.parent / "transcricao.json"
        transcricao = ler_json(caminho_transcricao) if caminho_transcricao.exists() else None
        try:
            for corte in ler_json(caminho):
                if corte.get("status") == "aprovado":
                    aprovados.append((corte, transcricao))
                elif corte.get("status") == "descartado":
                    descartados.append((corte, transcricao))
        except Exception as erro:
            print(f"AVISO: não consegui ler {caminho}: {erro}")
    if not aprovados and not descartados:
        return ""

    partes = []
    if aprovados:
        partes.append("O usuário GOSTOU de:")
        # Passo 19: os 5 mais recentes de cada tipo (sem avaliado_em, vem primeiro).
        recentes = sorted(aprovados, key=lambda par: par[0].get("avaliado_em", ""))[-5:]
        for corte, transcricao in recentes:
            falas = _falas_de(corte, transcricao)
            partes.append(f"- {corte['motivo']} Falas: {falas}")
    if descartados:
        partes.append("O usuário NÃO GOSTOU de:")
        recentes = sorted(descartados, key=lambda par: par[0].get("avaliado_em", ""))[-5:]
        for corte, transcricao in recentes:
            falas = _falas_de(corte, transcricao)
            partes.append(f"- {corte['motivo']} Falas: {falas}")
    return "\n".join(partes)


def executar(video: Path, pasta: Path) -> None:
    transcricao = ler_json(pasta / "transcricao.json")
    caminho_eventos = pasta / "eventos.json"
    eventos = ler_json(caminho_eventos) if caminho_eventos.exists() else []

    # Passo 14: acrescenta os exemplos do humor do usuário ao prompt, se existirem.
    prompt = PROMPT
    exemplos = _exemplos_humor()
    if exemplos:
        prompt = PROMPT + "\n" + exemplos

    candidatos = []
    blocos_falhados = 0
    for bloco_inicio, bloco_fim in _montar_blocos(transcricao["duracao"]):
        linhas = _linhas_do_bloco(transcricao, eventos, bloco_inicio, bloco_fim)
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
            if _validar(trecho, bloco_inicio, bloco_fim):
                candidatos.append(trecho.model_dump())
            else:
                print(f"Trecho inválido descartado: {trecho.model_dump()}")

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