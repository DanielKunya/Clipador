"""Funções utilitárias compartilhadas por todos os módulos."""

import json
import subprocess
import sys
from pathlib import Path


def pasta_do_video(video: Path) -> Path:
    """Passo 28: devolve `saida/<video.stem>/` garantindo que a pasta é deste
    vídeo exato. Em `origem.json` ficam caminho absoluto, tamanho e data de
    modificação (sem hash do vídeo inteiro, que é lento). Se a pasta base já
    pertence a outro vídeo, usa `saida/<nome>_2`, `_3` etc. e reutiliza a que
    tiver a mesma origem. Saídas antigas sem `origem.json` são adotadas."""
    base = Path("saida") / video.stem
    if not video.exists():
        # Sem arquivo dá para conferir a origem; mantém o comportamento antigo.
        pasta = base
        pasta.mkdir(parents=True, exist_ok=True)
        return pasta
    video = video.resolve()
    info = video.stat()
    origem_atual = {
        "caminho": str(video),
        "tamanho": info.st_size,
        "modificado": info.st_mtime,
    }
    numero = 1
    while True:
        pasta = base if numero == 1 else base.with_name(f"{base.name}_{numero}")
        caminho_origem = pasta / "origem.json"
        if caminho_origem.exists():
            try:
                antiga = ler_json(caminho_origem)
            except (OSError, ValueError):
                antiga = None
            if (isinstance(antiga, dict)
                    and antiga.get("tamanho") == origem_atual["tamanho"]
                    and antiga.get("modificado") == origem_atual["modificado"]):
                # Mesma origem: reutiliza esta pasta.
                pasta.mkdir(parents=True, exist_ok=True)
                return pasta
            # Origem diferente (ou JSON corrompido): tenta a próxima.
        else:
            # Sem origem.json: saída antiga ou pasta nova — adota e cria o arquivo.
            pasta.mkdir(parents=True, exist_ok=True)
            salvar_json(caminho_origem, origem_atual)
            return pasta
        numero += 1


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


# Passo 39: cache do resultado de `tem_nvenc()` (None = ainda não perguntado),
# para não chamar o FFmpeg uma vez por corte.
_NVENC = None


def tem_nvenc() -> bool:
    """Passos 39 e 56: testa a GPU de verdade — codifica 1 quadro com
    `h264_nvenc` e joga o resultado no nulo (nenhum arquivo é gravado). Ter o
    encoder na lista (`ffmpeg -encoders`) não bastava: placa com driver quebrado
    também "tem" o encoder. Sem FFmpeg ou sem GPU utilizável, devolve False
    (quem chama decide o que fazer)."""
    global _NVENC
    if _NVENC is None:
        try:
            resultado = subprocess.run(
                [
                    "ffmpeg", "-hide_banner",
                    "-f", "lavfi", "-i", "color=c=black:s=256x256:r=25",
                    "-frames:v", "1",
                    "-c:v", "h264_nvenc",
                    "-f", "null", "-",
                ],
                check=True, capture_output=True,
            )
            _NVENC = resultado.returncode == 0
        except (OSError, subprocess.SubprocessError):
            _NVENC = False
    return _NVENC


def _args_codec() -> list[str]:
    """Passo 39: usa `h264_nvenc` quando há GPU NVIDIA com NVENC; sem NVENC,
    cai para `libx264` (CPU), com qualidade equivalente (crf 23). Passo 56:
    mora em `util.py` e é usado por `cortar`, `legendas` e `compilar`."""
    if tem_nvenc():
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "23",
                "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p"]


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