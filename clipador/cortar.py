"""Passo 6: corta os clipes com ffmpeg (h264_nvenc + loudnorm) e salva `arquivo` em cortes.json."""

import subprocess
from pathlib import Path

from clipador.util import cli, ler_json, salvar_json


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")
    pasta_clipes = pasta / "clipes"
    pasta_clipes.mkdir(parents=True, exist_ok=True)

    for corte in cortes:
        if corte["status"] == "descartado":
            continue
        duracao = corte["fim"] - corte["inicio"]
        nome = f"corte_{corte['id']:03d}.mp4"
        destino = pasta_clipes / nome
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-ss", str(corte["inicio"]),
                "-i", str(video),
                "-t", str(duracao),
                "-map", "0:v:0", "-map", "0:a:0",
                "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "23", "-pix_fmt", "yuv420p",
                "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
                str(destino),
            ],
            check=True,
        )
        corte["arquivo"] = str(destino)
        print(f"Corte {corte['id']} pronto: {destino}")

    salvar_json(pasta / "cortes.json", cortes)


if __name__ == "__main__":
    cli(executar)