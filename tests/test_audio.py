"""Passo 64: a extração de áudio passa por `aresample=async=1:first_pts=0`
para que buracos na gravação da live não "encolham" a timeline do som."""

import sys
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import clipador.audio as audio  # noqa: E402


def _falso_run(comandos):
    """Falso `subprocess.run` que registra o comando e cria o arquivo de saída
    (o último argumento) para o `tmp.replace(audio)` funcionar."""
    def falso_run(cmd, **kwargs):
        comandos.append(cmd)
        Path(cmd[-1]).write_bytes(b"RIFFxxxx")
        return SimpleNamespace(returncode=0)
    return falso_run


def test_executar_uma_faixa_usa_aresample(tmp_path, monkeypatch):
    comandos = []
    monkeypatch.setattr(audio, "_tem_audio", lambda video: True)
    monkeypatch.setattr(audio, "faixas_a_usar", lambda video: [0])
    monkeypatch.setattr(audio.subprocess, "run", _falso_run(comandos))

    audio.executar(tmp_path / "video.mp4", tmp_path)

    filtro = comandos[0][comandos[0].index("-af") + 1]
    assert filtro == "aresample=async=1:first_pts=0"


def test_executar_varias_faixas_mistura_com_aresample(tmp_path, monkeypatch):
    comandos = []
    monkeypatch.setattr(audio, "_tem_audio", lambda video: True)
    monkeypatch.setattr(audio, "faixas_a_usar", lambda video: [0, 1])
    monkeypatch.setattr(audio.subprocess, "run", _falso_run(comandos))

    audio.executar(tmp_path / "video.mp4", tmp_path)

    filtro = comandos[0][comandos[0].index("-filter_complex") + 1]
    assert "amix=inputs=2:normalize=0" in filtro
    # O aresample vem depois do amix, antes do loudnorm.
    assert filtro.index("amix") < filtro.index("aresample=async=1:first_pts=0")
    assert filtro.index("aresample=async=1:first_pts=0") < filtro.index("loudnorm")