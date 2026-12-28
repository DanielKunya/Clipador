"""Passos 3 e 56: transcreve o áudio com faster-whisper e salva
`transcricao.json`; também grava em `config_usada.json` as configurações usadas
na transcrição, para avisar quando mudarem."""

import os
import sys
import sysconfig
from pathlib import Path

import config
from clipador.util import cli, ler_json, salvar_json


def _config_usada() -> dict:
    """Passo 56: as quatro configurações que afetam o áudio e a transcrição —
    gravadas em `config_usada.json` quando a transcrição é feita."""
    return {
        "MODELO_WHISPER": config.MODELO_WHISPER,
        "IDIOMA": config.IDIOMA,
        "VOCABULARIO": config.VOCABULARIO,
        "FAIXAS_AUDIO": list(config.FAIXAS_AUDIO),
    }


def _avisar_config_mudou(pasta: Path) -> bool:
    """Passo 56: se `config_usada.json` existir e alguma das quatro
    configurações tiver mudado desde a transcrição, avisa para usar
    `--refazer audio`. Devolve True quando mudou."""
    caminho = pasta / "config_usada.json"
    if not caminho.exists():
        return False
    try:
        usada = ler_json(caminho)
    except (OSError, ValueError):
        return False
    if usada == _config_usada():
        return False
    print("AVISO: MODELO_WHISPER, IDIOMA, VOCABULARIO ou FAIXAS_AUDIO mudaram"
          " desde a última transcrição.")
    print("AVISO: use `--refazer audio` para aproveitar as mudanças.")
    return True


def executar(video: Path, pasta: Path) -> None:
    transcricao = pasta / "transcricao.json"
    if transcricao.exists():
        # Passo 56: avisa se a configuração mudou desde a transcrição.
        _avisar_config_mudou(pasta)
        print(f"Transcrição já existe: {transcricao}")
        return

    # ANTES de importar faster_whisper, adiciona as bibliotecas da GPU ao PATH.
    purelib = sysconfig.get_paths()["purelib"]
    for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin"):
        pasta_cuda = Path(purelib) / sub
        if pasta_cuda.exists():
            os.environ["PATH"] = str(pasta_cuda) + os.pathsep + os.environ["PATH"]

    from faster_whisper import WhisperModel

    modelo = WhisperModel(config.MODELO_WHISPER, device="cuda", compute_type="int8_float16")
    kwargs = {
        "language": config.IDIOMA,
        "vad_filter": True,
        "word_timestamps": True,
        # Passo 32: não condicionar no texto anterior evita repetições inventadas.
        "condition_on_previous_text": False,
    }
    # Passo 32: vocabulário guia a transcrição quando preenchido.
    if config.VOCABULARIO.strip():
        kwargs["initial_prompt"] = config.VOCABULARIO
    segmentos, info = modelo.transcribe(str(pasta / "audio.wav"), **kwargs)

    lista_segmentos = []
    for seg in segmentos:
        palavras = [
            {"inicio": p.start, "fim": p.end, "palavra": p.word}
            for p in (seg.words or [])
        ]
        lista_segmentos.append({
            "inicio": seg.start,
            "fim": seg.end,
            "texto": seg.text,
            "palavras": palavras,
        })

    dados = {"duracao": info.duration, "segmentos": lista_segmentos}
    salvar_json(transcricao, dados)
    # Passo 56: grava a configuração usada, para os próximos avisos.
    salvar_json(pasta / "config_usada.json", _config_usada())
    print(f"Transcrição salva: {transcricao} ({len(lista_segmentos)} segmentos)")


if __name__ == "__main__":
    cli(executar)