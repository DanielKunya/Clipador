"""Passo 39: escolha do encoder em cortar.py (h264_nvenc ou libx264) — sem
exigir FFmpeg nem GPU nos testes."""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import clipador.cortar as cortar  # noqa: E402
import clipador.util as util  # noqa: E402


def test_args_codec_com_nvenc(monkeypatch):
    monkeypatch.setattr(cortar, "tem_nvenc", lambda: True)
    args = cortar._args_codec()
    assert args[:2] == ["-c:v", "h264_nvenc"]
    assert "libx264" not in args
    assert "-pix_fmt" in args and "yuv420p" in args


def test_args_codec_sem_nvenc_usa_libx264(monkeypatch):
    monkeypatch.setattr(cortar, "tem_nvenc", lambda: False)
    args = cortar._args_codec()
    assert args[:2] == ["-c:v", "libx264"]
    assert "-crf" in args
    assert "h264_nvenc" not in args


def test_tem_nvenc_detecta_encoder(monkeypatch):
    class _Resultado:
        stdout = " encoders ...\n V ---> h264_nvenc H.264 NVENC\n"
    monkeypatch.setattr(util, "_NVENC", None)
    monkeypatch.setattr(util.subprocess, "run", lambda *a, **k: _Resultado())
    assert util.tem_nvenc() is True


def test_tem_nvenc_sem_o_encoder(monkeypatch):
    class _Resultado:
        stdout = " encoders ...\n V ---> libx264 H.264\n"
    monkeypatch.setattr(util, "_NVENC", None)
    monkeypatch.setattr(util.subprocess, "run", lambda *a, **k: _Resultado())
    assert util.tem_nvenc() is False


def test_tem_nvenc_sem_ffmpeg_devolve_false(monkeypatch):
    def explode(*a, **k):
        raise FileNotFoundError("ffmpeg não existe")
    monkeypatch.setattr(util, "_NVENC", None)
    monkeypatch.setattr(util.subprocess, "run", explode)
    assert util.tem_nvenc() is False