"""Funções utilitárias compartilhadas por todos os módulos."""

import json
import subprocess
import sys
from pathlib import Path


def pasta_do_video(video: Path) -> Path:
    """Cria e devolve `saida/<video.stem>/`."""
    pasta = Path("saida") / video.stem
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def ler_json(caminho: Path):
    """Lê um arquivo JSON com utf-8."""
    with open(caminho, "r", encoding="utf-8") as arq:
        return json.load(arq)


def salvar_json(caminho: Path, dados) -> None:
    """Grava JSON em `.tmp` e depois faz `replace` (seguro contra queda de energia)."""
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as arq:
        json.dump(dados, arq, ensure_ascii=False, indent=2)
    tmp.replace(caminho)


def duracao(video: Path) -> float:
    """Duração do vídeo em segundos via ffprobe."""
    resultado = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "csv=p=0",
            str(video),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(resultado.stdout.strip())


def cli(executar) -> None:
    """Lê sys.argv[1], confere se o arquivo existe e chama executar(video, pasta)."""
    if len(sys.argv) < 2:
        print("Uso: python -m clipador.<modulo> <video>")
        sys.exit(1)
    video = Path(sys.argv[1])
    if not video.exists():
        print(f"Arquivo não encontrado: {video}")
        sys.exit(1)
    executar(video, pasta_do_video(video))