"""Passo 39: escolha do encoder (h264_nvenc ou libx264). Passo 56:
`_args_codec` mora em `util.py` (usado por cortar, legendas e compilar) e
`tem_nvenc` testa a GPU de verdade codificando 1 quadro — os testes simulam o
FFmpeg com monkeypatch, sem exigir GPU."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import clipador.cortar as cortar  # noqa: E402
import clipador.legendas as legendas  # noqa: E402
import clipador.compilar as compilar  # noqa: E402
import clipador.util as util  # noqa: E402


# --- _args_codec (Passo 56: agora em util.py) -------------------------------

def test_args_codec_mora_em_util_e_os_tres_modulos_usam_o_mesmo():
    # cortar, legendas e compilar importaram a mesma função de util.
    assert cortar._args_codec is util._args_codec
    assert legendas._args_codec is util._args_codec
    assert compilar._args_codec is util._args_codec


def test_args_codec_com_nvenc(monkeypatch):
    monkeypatch.setattr(util, "tem_nvenc", lambda: True)
    args = util._args_codec()
    assert args[:2] == ["-c:v", "h264_nvenc"]
    assert "libx264" not in args
    assert "-pix_fmt" in args and "yuv420p" in args


def test_args_codec_sem_nvenc_usa_libx264(monkeypatch):
    monkeypatch.setattr(util, "tem_nvenc", lambda: False)
    args = util._args_codec()
    assert args[:2] == ["-c:v", "libx264"]
    assert "-crf" in args
    assert "h264_nvenc" not in args


# --- tem_nvenc (Passo 56: codifica 1 quadro de verdade) ---------------------

def test_tem_nvenc_codifica_um_quadro(monkeypatch):
    comandos, kwargs_vistos = [], []

    def falso_run(cmd, **kwargs):
        comandos.append(cmd)
        kwargs_vistos.append(kwargs)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(util, "_NVENC", None)
    monkeypatch.setattr(util.subprocess, "run", falso_run)
    assert util.tem_nvenc() is True
    # Codificou 1 quadro de h264_nvenc e jogou no nulo (nenhum arquivo gerado).
    cmd = comandos[0]
    assert cmd[0] == "ffmpeg"
    assert "-c:v" in cmd and "h264_nvenc" in cmd
    assert "-frames:v" in cmd and cmd[cmd.index("-frames:v") + 1] == "1"
    assert "null" in cmd
    assert cmd[-1] == "-"
    # check=True e capture_output=True: sem texto no terminal.
    assert kwargs_vistos[0]["check"] is True
    assert kwargs_vistos[0]["capture_output"] is True


def test_tem_nvenc_guarda_o_resultado_no_cache(monkeypatch):
    chamadas = []

    def falso_run(cmd, **kwargs):
        chamadas.append(cmd)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(util, "_NVENC", None)
    monkeypatch.setattr(util.subprocess, "run", falso_run)
    assert util.tem_nvenc() is True
    assert util.tem_nvenc() is True
    # A segunda vez usou o cache — o FFmpeg não foi chamado de novo.
    assert len(chamadas) == 1


def test_tem_nvenc_sem_gpu_devolve_false(monkeypatch):
    def falso_run(cmd, **kwargs):
        # Com check=True, um returncode != 0 vira CalledProcessError.
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(util, "_NVENC", None)
    monkeypatch.setattr(util.subprocess, "run", falso_run)
    assert util.tem_nvenc() is False


def test_tem_nvenc_sem_ffmpeg_devolve_false(monkeypatch):
    def explode(*a, **k):
        raise FileNotFoundError("ffmpeg não existe")

    monkeypatch.setattr(util, "_NVENC", None)
    monkeypatch.setattr(util.subprocess, "run", explode)
    assert util.tem_nvenc() is False