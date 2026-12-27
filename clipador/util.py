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


def ler_progresso(pasta: Path) -> dict:
    """Passo 16: lê `progresso.json`; status de etapa ausente = pendente."""
    caminho = pasta / "progresso.json"
    if caminho.exists():
        try:
            return ler_json(caminho)
        except (OSError, ValueError):
            return {}
    return {}


def marcar_progresso(pasta: Path, etapa: str) -> None:
    """Passo 16: grava a etapa como concluída em `progresso.json`."""
    progresso = ler_progresso(pasta)
    progresso[etapa] = "concluido"
    salvar_json(pasta / "progresso.json", progresso)


def limpar_progresso(pasta: Path, etapas: list[str]) -> None:
    """Passo 16: apaga o status de várias etapas (voltam a ficar pendentes)."""
    caminho = pasta / "progresso.json"
    if not caminho.exists():
        return
    progresso = ler_progresso(pasta)
    mudou = False
    for etapa in etapas:
        if progresso.pop(etapa, None) is not None:
            mudou = True
    if mudou:
        salvar_json(caminho, progresso)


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