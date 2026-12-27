"""Passos 6 e 20: corta os clipes com ffmpeg (h264_nvenc + loudnorm) e salva `arquivo` em cortes.json."""

import subprocess
from pathlib import Path

from clipador.util import cli, duracao, ler_json, salvar_json


def cortar_um(video: Path, pasta: Path, corte: dict) -> None:
    """Passo 20: corta um único clipe. Valida `0 <= inicio < fim <= duracao`
    do vídeo e grava o caminho do clipe em `corte["arquivo"]`."""
    duracao_total = duracao(video)
    inicio, fim = corte["inicio"], corte["fim"]
    if not 0 <= inicio < fim <= duracao_total:
        raise ValueError(
            f"Corte {corte['id']}: tempos inválidos "
            f"(início={inicio}, fim={fim}, duração do vídeo={duracao_total:.2f}s)."
        )
    duracao_corte = fim - inicio
    pasta_clipes = pasta / "clipes"
    pasta_clipes.mkdir(parents=True, exist_ok=True)
    nome = f"corte_{corte['id']:03d}.mp4"
    destino = pasta_clipes / nome
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-ss", str(inicio),
            "-i", str(video),
            "-t", str(duracao_corte),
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


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")

    for corte in cortes:
        if corte["status"] == "descartado":
            continue
        cortar_um(video, pasta, corte)

    salvar_json(pasta / "cortes.json", cortes)


if __name__ == "__main__":
    cli(executar)
