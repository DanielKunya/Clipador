"""Passo 3: transcreve o áudio com faster-whisper e salva `transcricao.json`."""

import os
import sys
import sysconfig
from pathlib import Path

import config
from clipador.util import cli, salvar_json


def executar(video: Path, pasta: Path) -> None:
    transcricao = pasta / "transcricao.json"
    if transcricao.exists():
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
    print(f"Transcrição salva: {transcricao} ({len(lista_segmentos)} segmentos)")


if __name__ == "__main__":
    cli(executar)