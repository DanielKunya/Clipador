"""Passo 2: extrai o áudio do vídeo para `audio.wav` (mono, 16000 Hz, PCM 16 bits)."""

import subprocess
from pathlib import Path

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


def executar(video: Path, pasta: Path) -> None:
    # Passo 17: erro claro quando o vídeo não tem faixa de áudio.
    if not _tem_audio(video):
        raise SystemExit("Este vídeo não tem áudio")

    audio = pasta / "audio.wav"
    if audio.exists():
        print(f"Áudio já existe: {audio}")
        return

    tmp = pasta / "audio.tmp.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(video),
            "-vn", "-map", "0:a:0",
            "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            str(tmp),
        ],
        check=True,
    )
    tmp.replace(audio)
    print(f"Áudio extraído: {audio}")


if __name__ == "__main__":
    cli(executar)