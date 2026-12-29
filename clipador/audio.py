"""Passos 2, 17 e 33: extrai o áudio do vídeo para `audio.wav` (mono, 16000 Hz, PCM 16 bits)."""

import subprocess
from pathlib import Path

import config
from clipador.util import cli


def _tem_audio(video: Path) -> bool:
    """Passo 17: usa ffprobe para conferir se o vídeo tem faixa de áudio."""
    resultado = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=index",
            "-of", "csv=p=0",
            str(video),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return bool(resultado.stdout.strip())


def faixas_disponiveis(video: Path) -> int:
    """Passo 33: conta as faixas de áudio do vídeo com ffprobe."""
    resultado = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=index",
            "-of", "csv=p=0",
            str(video),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return len([linha for linha in resultado.stdout.splitlines() if linha.strip()])


def faixas_a_usar(video: Path) -> list[int]:
    """Passo 33: as faixas de `config.FAIXAS_AUDIO` que existem no vídeo.
    Se nenhuma existir (ou a lista for vazia), volta para a faixa 0."""
    total = faixas_disponiveis(video)
    faixas = [i for i in config.FAIXAS_AUDIO if 0 <= i < total]
    return faixas or [0]


def executar(video: Path, pasta: Path) -> None:
    # Passo 17: erro claro quando o vídeo não tem faixa de áudio.
    if not _tem_audio(video):
        raise SystemExit("Este vídeo não tem áudio")

    audio = pasta / "audio.wav"
    if audio.exists():
        print(f"Áudio já existe: {audio}")
        return

    tmp = pasta / "audio.tmp.wav"
    faixas = faixas_a_usar(video)
    args = ["ffmpeg", "-y", "-i", str(video)]
    if len(faixas) == 1:
        # Passo 33: comportamento antigo, uma faixa só.
        # Passo 64: `aresample=async=1` reconstrói a timeline do áudio (buracos
        # na gravação da live não "encolhem" o som); `first_pts=0` ancora o
        # começo no zero.
        args += ["-vn", "-map", f"0:a:{faixas[0]}",
                 "-af", "aresample=async=1:first_pts=0"]
    else:
        # Passo 33: mistura as faixas sem normalização e aplica loudnorm depois.
        entradas = "".join(f"[0:a:{i}]" for i in faixas)
        filtro = (f"{entradas}amix=inputs={len(faixas)}:normalize=0,"
                  f"aresample=async=1:first_pts=0,"
                  f"loudnorm=I=-14:TP=-1.5:LRA=11[a]")
        args += ["-vn", "-filter_complex", filtro, "-map", "[a]"]
    args += [
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
        str(tmp),
    ]
    subprocess.run(args, check=True)
    tmp.replace(audio)
    print(f"Áudio extraído: {audio} (faixas {faixas})")


if __name__ == "__main__":
    cli(executar)