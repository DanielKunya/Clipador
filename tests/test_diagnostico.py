"""Passo 39: diagnóstico do ambiente — sem exigir FFmpeg, Ollama ou GPU."""

import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import diagnostico  # noqa: E402


class _Resultado:
    """Substituto mínimo de CompletedProcess só com `stdout`."""

    def __init__(self, stdout=""):
        self.stdout = stdout


class _RespostaHTTP:
    """Context manager que imita a resposta de `urllib.request.urlopen`."""

    def __init__(self, dados):
        self._dados = dados

    def read(self):
        return json.dumps(self._dados).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_checar_python_sempre_ok():
    nivel, texto = diagnostico.checar_python()
    assert nivel == diagnostico.OK
    assert "Python" in texto


def test_checar_ffmpeg_encontrado(monkeypatch):
    monkeypatch.setattr(
        diagnostico.subprocess, "run",
        lambda *a, **k: _Resultado("ffmpeg version 7.1\nlibx264 incluído"))
    nivel, texto = diagnostico.checar_ffmpeg()
    assert nivel == diagnostico.OK
    assert "ffmpeg version 7.1" in texto


def test_checar_ffmpeg_ausente(monkeypatch):
    def explode(*a, **k):
        raise FileNotFoundError("ffmpeg não existe")
    monkeypatch.setattr(diagnostico.subprocess, "run", explode)
    nivel, texto = diagnostico.checar_ffmpeg()
    assert nivel == diagnostico.FALHA
    assert "não encontrado" in texto


def test_checar_ffprobe_ausente(monkeypatch):
    def explode(*a, **k):
        raise FileNotFoundError("ffprobe não existe")
    monkeypatch.setattr(diagnostico.subprocess, "run", explode)
    nivel, texto = diagnostico.checar_ffprobe()
    assert nivel == diagnostico.FALHA
    assert "ffprobe" in texto


def test_checar_nvenc_com_gpu(monkeypatch):
    monkeypatch.setattr(diagnostico, "tem_nvenc", lambda: True)
    nivel, texto = diagnostico.checar_nvenc()
    assert nivel == diagnostico.OK
    assert "h264_nvenc" in texto


def test_checar_nvenc_sem_gpu_avisa_libx264(monkeypatch):
    monkeypatch.setattr(diagnostico, "tem_nvenc", lambda: False)
    nivel, texto = diagnostico.checar_nvenc()
    assert nivel == diagnostico.AVISO
    assert "libx264" in texto


def test_checar_ollama_rodando(monkeypatch):
    monkeypatch.setattr(
        diagnostico.urllib.request, "urlopen",
        lambda *a, **k: _RespostaHTTP({"version": "0.6.5"}))
    nivel, texto = diagnostico.checar_ollama()
    assert nivel == diagnostico.OK
    assert "0.6.5" in texto


def test_checar_ollama_fora_do_ar(monkeypatch):
    def explode(*a, **k):
        raise OSError("conexão recusada")
    monkeypatch.setattr(diagnostico.urllib.request, "urlopen", explode)
    nivel, texto = diagnostico.checar_ollama()
    assert nivel == diagnostico.FALHA


def test_checar_modelo_instalado(monkeypatch):
    monkeypatch.setattr(diagnostico.config, "MODELO_IA", "qwen3:8b")
    monkeypatch.setattr(
        diagnostico.urllib.request, "urlopen",
        lambda *a, **k: _RespostaHTTP(
            {"models": [{"name": "llama3:latest"}, {"name": "qwen3:8b"}]}))
    nivel, texto = diagnostico.checar_modelo()
    assert nivel == diagnostico.OK
    assert "qwen3:8b" in texto


def test_checar_modelo_ausente(monkeypatch):
    monkeypatch.setattr(diagnostico.config, "MODELO_IA", "qwen3:8b")
    monkeypatch.setattr(
        diagnostico.urllib.request, "urlopen",
        lambda *a, **k: _RespostaHTTP({"models": [{"name": "llama3:latest"}]}))
    nivel, texto = diagnostico.checar_modelo()
    assert nivel == diagnostico.FALHA
    assert "ollama pull qwen3:8b" in texto


def test_checar_modelo_exige_nome_exato(monkeypatch):
    # Passo 48: `qwen3:4b` não vale para `qwen3:8b` — só o nome exato conta.
    monkeypatch.setattr(diagnostico.config, "MODELO_IA", "qwen3:8b")
    monkeypatch.setattr(
        diagnostico.urllib.request, "urlopen",
        lambda *a, **k: _RespostaHTTP({"models": [{"name": "qwen3:4b"}]}))
    nivel, _ = diagnostico.checar_modelo()
    assert nivel == diagnostico.FALHA


def test_checar_modelo_sem_ollama_e_aviso(monkeypatch):
    def explode(*a, **k):
        raise OSError("conexão recusada")
    monkeypatch.setattr(diagnostico.urllib.request, "urlopen", explode)
    nivel, _ = diagnostico.checar_modelo()
    assert nivel == diagnostico.AVISO


def test_checar_cuda_ok(monkeypatch):
    monkeypatch.setattr(
        diagnostico.subprocess, "run",
        lambda *a, **k: _Resultado("NVIDIA GeForce RTX 3060, 12288 MiB\n"))
    nivel, texto = diagnostico.checar_cuda()
    assert nivel == diagnostico.OK
    assert "RTX 3060" in texto


def test_checar_cuda_ausente_e_aviso(monkeypatch):
    def explode(*a, **k):
        raise FileNotFoundError("nvidia-smi não existe")
    monkeypatch.setattr(diagnostico.subprocess, "run", explode)
    nivel, texto = diagnostico.checar_cuda()
    assert nivel == diagnostico.AVISO
    assert "GPU" in texto


def test_checar_disco_sempre_responde_gb():
    # Usa o disco real (não depende de subprocess); só confere o formato.
    nivel, texto = diagnostico.checar_disco()
    assert nivel in (diagnostico.OK, diagnostico.AVISO)
    assert "GB" in texto


def test_principal_retorna_1_com_falha(monkeypatch, capsys):
    monkeypatch.setattr(diagnostico, "CHECAGENS", [
        diagnostico.checar_python,
        lambda: (diagnostico.FALHA, "algo quebrou"),
    ])
    codigo = diagnostico.principal()
    saida = capsys.readouterr().out
    assert codigo == 1
    assert "[FALHA] algo quebrou" in saida
    assert "problema(s) crítico(s)" in saida


def test_principal_retorna_0_tudo_ok(monkeypatch, capsys):
    monkeypatch.setattr(diagnostico, "CHECAGENS", [
        diagnostico.checar_python,
        lambda: (diagnostico.OK, "tudo bem"),
    ])
    codigo = diagnostico.principal()
    saida = capsys.readouterr().out
    assert codigo == 0
    assert "Tudo pronto" in saida