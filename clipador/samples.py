"""Passo 65: a pasta `samples/` ensina o gosto do usuário com clipes prontos.

Para cada vídeo novo em `samples/engracado/` ou `samples/interessante/`:
extrai o áudio, transcreve e detecte eventos (reaproveitando `audio`,
`transcrever` e `eventos` numa pasta temporária `saida/_samples/<nome>/`),
peçe à IA uma frase (até 20 palavras) de "por que este trecho funciona" e
grave tudo em `dados/exemplos.json`. A pasta temporária é apagada no fim.

Vídeo já gravado não é processado de novo; o usuário pode apagar os vídeos —
o exemplo continua. `notas` e `reavaliar` usam `montar_exemplos()` para por
até 8 exemplos de cada tipo (os mais novos, no máximo 3000 letras no total)
no prompt."""

import shutil
from pathlib import Path

import ollama
from pydantic import BaseModel

import config
from clipador import audio, eventos, transcrever
from clipador.util import ler_json, salvar_json

# Passo 65: as duas pastas de samples, uma por tipo de exemplo.
PASTAS = {"engracado": Path("samples/engracado"),
          "interessante": Path("samples/interessante")}
# Passo 65: onde ficam os exemplos gravados (o usuário pode apagar os vídeos;
# o exemplo continua porque é gravado aqui, com nome, tamanho, tipo, falas,
# eventos e o "porque" da IA).
ARQUIVO_EXEMPLOS = Path("dados/exemplos.json")
EXTENSOES = {".mp4", ".mkv", ".mov"}
# Passo 65: falas de até 400 letras; "porque" de até 20 palavras; até 8
# exemplos de cada tipo no prompt, 3000 letras no total.
MAX_FALAS = 400
MAX_PALAVRAS_PORQUE = 20
MAX_EXEMPLOS_POR_TIPO = 8
MAX_TOTAL_EXEMPLOS = 3000

PROMPT_PORQUE = """O usuário escolheu este trecho de uma live como exemplo de um bom momento {tipo}.
Abaixo estão as falas transcritas do trecho.
Escreva UMA frase, de no máximo 20 palavras, explicando por que este trecho funciona como exemplo de {tipo}.
Responda somente com a frase."""


class Porque(BaseModel):
    porque: str


def _ler_exemplos() -> list[dict]:
    """Lê `dados/exemplos.json`; devolve lista vazia se não existe ou está
    corrompido."""
    if not ARQUIVO_EXEMPLOS.exists():
        return []
    try:
        dados = ler_json(ARQUIVO_EXEMPLOS)
    except (OSError, ValueError) as erro:
        print(f"AVISO: não consegui ler {ARQUIVO_EXEMPLOS}: {erro}")
        return []
    return dados if isinstance(dados, list) else []


def _videos_novos() -> list[tuple[Path, str]]:
    """Passo 65: vídeos nas duas pastas cujo nome ainda não está em
    `dados/exemplos.json` (já gravado não é processado de novo)."""
    conhecidos = {exemplo.get("nome") for exemplo in _ler_exemplos()}
    novos = []
    for tipo, pasta in PASTAS.items():
        if not pasta.is_dir():
            continue
        for video in sorted(pasta.iterdir()):
            if video.suffix.lower() in EXTENSOES and video.name not in conhecidos:
                novos.append((video, tipo))
    return novos


def ha_samples_novos() -> bool:
    """True se existe algum vídeo novo nas pastas de samples."""
    return bool(_videos_novos())


def _pedir_porque(falas: str, tipo: str) -> str:
    """Passo 65: pede à IA a frase de até 20 palavras; se vierem mais
    palavras, corta nas primeiras 20."""
    resposta = ollama.chat(
        model=config.MODELO_IA,
        messages=[
            {"role": "system", "content": PROMPT_PORQUE.format(tipo=tipo)},
            {"role": "user", "content": falas},
        ],
        format=Porque.model_json_schema(),
        think=False,
        options={"temperature": 0.2, "num_ctx": 4096},
    )
    porque = Porque.model_validate_json(resposta.message.content).porque
    palavras = porque.split()
    return " ".join(palavras[:MAX_PALAVRAS_PORQUE])


def processar_sample(video: Path, tipo: str) -> dict:
    """Passo 65: roda áudio, transcrição e eventos numa pasta temporária
    `saida/_samples/<nome>/`, pede o "porque" à IA e devolve o registro
    ({nome, tamanho, tipo, falas, eventos, porque}). Apaga a pasta
    temporária no fim, mesmo com erro."""
    pasta = Path("saida") / "_samples" / video.stem
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        audio.executar(video, pasta)
        transcrever.executar(video, pasta)
        eventos.executar(video, pasta)
        transcricao = ler_json(pasta / "transcricao.json")
        caminho_eventos = pasta / "eventos.json"
        eventos_list = ler_json(caminho_eventos) if caminho_eventos.exists() else []
        falas = " ".join(seg["texto"].strip()
                         for seg in transcricao["segmentos"]).replace("\n", " ")
        return {
            "nome": video.name,
            "tamanho": video.stat().st_size,
            "tipo": tipo,
            "falas": falas[:MAX_FALAS],
            "eventos": eventos_list,
            "porque": _pedir_porque(falas[:MAX_FALAS], tipo),
        }
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def processar_samples() -> int:
    """Passo 65: processa todos os samples novos e acrescenta em
    `dados/exemplos.json` (gravando um por um, para não perder o que já foi
    feito). Um sample com erro não é gravado e não para os outros. Devolve
    quantos foram processados."""
    exemplos = _ler_exemplos()
    conhecidos = {exemplo.get("nome") for exemplo in exemplos}
    processados = 0
    for tipo, pasta in PASTAS.items():
        if not pasta.is_dir():
            continue
        for video in sorted(pasta.iterdir()):
            if video.suffix.lower() not in EXTENSOES or video.name in conhecidos:
                continue
            print(f"=== sample {video.name} ({tipo}) ===")
            try:
                exemplo = processar_sample(video, tipo)
            except (Exception, SystemExit) as erro:
                # SystemExit: `audio.executar` sai com SystemExit quando o
                # vídeo não tem áudio.
                print(f"AVISO: sample {video.name} falhou: {erro}")
                continue
            exemplos.append(exemplo)
            ARQUIVO_EXEMPLOS.parent.mkdir(parents=True, exist_ok=True)
            salvar_json(ARQUIVO_EXEMPLOS, exemplos)
            conhecidos.add(exemplo["nome"])
            processados += 1
    if processados:
        print(f"Samples processados: {processados} ({ARQUIVO_EXEMPLOS})")
    return processados


def montar_exemplos(limite: int = MAX_EXEMPLOS_POR_TIPO,
                    max_chars: int = MAX_TOTAL_EXEMPLOS) -> str:
    """Passo 65: até `limite` exemplos de cada tipo (os mais novos, que são os
    últimos da lista), no máximo `max_chars` letras no total. Devolve vazio
    quando não há exemplos."""
    exemplos = _ler_exemplos()
    if not exemplos:
        return ""
    linhas = []
    for tipo in ("engracado", "interessante"):
        do_tipo = [exemplo for exemplo in exemplos
                   if exemplo.get("tipo") == tipo][-limite:]
        if not do_tipo:
            continue
        linhas.append(f"Exemplos de trechos {tipo} que o usuário escolheu:")
        for exemplo in do_tipo:
            linha = (f"- {exemplo.get('porque', '')} "
                     f"Falas: {exemplo.get('falas', '')}")
            # Passo 77: se o exemplo tiver um motivo escrito pelo usuário
            # (`motivo_usuario` em `dados/exemplos.json`), ele vai junto.
            motivo = (exemplo.get("motivo_usuario") or "").strip()
            if motivo:
                linha += f" | Motivo do usuário: {motivo}"
            linhas.append(linha)
    texto = ""
    for linha in linhas:
        if len(texto) + len(linha) + 1 > max_chars:
            continue  # linha grande não cabe; tenta as menores depois dela
        texto += linha + "\n"
    return texto.strip()