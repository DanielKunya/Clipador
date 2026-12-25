"""Passo 2: extrai o áudio do vídeo para `audio.wav` (mono, 16000 Hz, PCM 16 bits)."""

import subprocess
from pathlib import Path

from clipador.util import cli


def executar(video: Path, pasta: Path) -> None:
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