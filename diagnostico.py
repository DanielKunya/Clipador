"""Passo 39: diagnóstico do ambiente antes de processar vídeos.

Confere: Python, FFmpeg, ffprobe, encoder h264_nvenc, Ollama, o modelo
definido em `config.py`, CUDA (nvidia-smi) e espaço em disco. Sem NVENC o
`cortar.py` cai para `libx264` (já tratado em `clipador/cortar.py`).

Uso: `python diagnostico.py` (código de saída 1 se houver problema crítico).
"""

import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

# Garante que `import config` e `import clipador` funcionem de qualquer pasta.
RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import config  # noqa: E402
from clipador.util import tem_nvenc  # noqa: E402

# Níveis possíveis de cada verificação.
OK = "ok"
AVISO = "aviso"
FALHA = "falha"

_OLLAMA_URL = "http://127.0.0.1:11434"


def _versao(ferramenta: str) -> str:
    """Primeira linha de `<ferramenta> -version` (ex.: 'ffmpeg version 7.x')."""
    resultado = subprocess.run(
        [ferramenta, "-version"], capture_output=True, text=True, check=True)
    linhas = resultado.stdout.splitlines()
    return linhas[0] if linhas else ferramenta


def checar_python() -> tuple[str, str]:
    versao = sys.version.split()[0]
    if sys.version_info < (3, 10):
        return AVISO, f"Python {versao} (recomendado 3.10 ou mais novo)"
    return OK, f"Python {versao}"


def checar_ffmpeg() -> tuple[str, str]:
    try:
        return OK, _versao("ffmpeg")
    except (OSError, subprocess.SubprocessError):
        return FALHA, "ffmpeg não encontrado no PATH"


def checar_ffprobe() -> tuple[str, str]:
    try:
        return OK, _versao("ffprobe")
    except (OSError, subprocess.SubprocessError):
        return FALHA, "ffprobe não encontrado no PATH"


def checar_nvenc() -> tuple[str, str]:
    if tem_nvenc():
        return OK, "encoder h264_nvenc disponível (GPU NVIDIA)"
    return AVISO, "h264_nvenc indisponível — cortar.py usará libx264 (CPU)"


def _ollama_json(caminho: str):
    """GET em `http://127.0.0.1:11434<caminho>` devolvendo o JSON."""
    with urllib.request.urlopen(_OLLAMA_URL + caminho, timeout=3) as resp:
        return json.loads(resp.read().decode("utf-8"))


def checar_ollama() -> tuple[str, str]:
    try:
        dados = _ollama_json("/api/version")
        return OK, f"Ollama rodando (versão {dados.get('version', '?')})"
    except Exception:
        return FALHA, f"Ollama não respondeu em {_OLLAMA_URL}"


def checar_modelo() -> tuple[str, str]:
    modelo = config.MODELO_IA
    try:
        dados = _ollama_json("/api/tags")
    except Exception:
        return AVISO, f"não foi possível verificar o modelo {modelo} (Ollama fora do ar?)"
    nomes = [m.get("name", "") for m in dados.get("models", [])]
    # Passo 48: exige o nome exato — `qwen3:4b` não vale para `qwen3:8b`.
    if any(n == modelo for n in nomes):
        return OK, f"modelo {modelo} instalado no Ollama"
    return FALHA, f"modelo {modelo} não encontrado (rode: ollama pull {modelo})"


def checar_cuda() -> tuple[str, str]:
    try:
        resultado = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total",
             "--format=csv,noheader"],
            capture_output=True, text=True, check=True)
        gpu = resultado.stdout.strip().splitlines()[0]
        return OK, f"GPU NVIDIA: {gpu}"
    except (OSError, subprocess.SubprocessError):
        return AVISO, "nvidia-smi não encontrado — sem GPU NVIDIA"


def checar_disco() -> tuple[str, str]:
    uso = shutil.disk_usage(RAIZ)
    livre_gb = uso.free / 1_000_000_000
    if livre_gb < 5:
        return AVISO, f"apenas {livre_gb:.1f} GB livres em disco (pouco para clipes)"
    return OK, f"{livre_gb:.1f} GB livres em disco"


# Ordem em que as verificações aparecem no relatório.
CHECAGENS = [
    checar_python,
    checar_ffmpeg,
    checar_ffprobe,
    checar_nvenc,
    checar_ollama,
    checar_modelo,
    checar_cuda,
    checar_disco,
]

_ROTULOS = {OK: "OK", AVISO: "AVISO", FALHA: "FALHA"}


def principal() -> int:
    """Roda todas as verificações, imprime o relatório e devolve o código de
    saída (1 se houver ao menos uma FALHA)."""
    print("Diagnóstico do Clipador")
    print("=" * 50)
    falhas = 0
    for checar in CHECAGENS:
        nivel, texto = checar()
        print(f"[{_ROTULOS[nivel]}] {texto}")
        if nivel == FALHA:
            falhas += 1
    print("=" * 50)
    if falhas:
        print(f"{falhas} problema(s) crítico(s) — corrija antes de processar.")
        return 1
    print("Tudo pronto para processar vídeos.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())