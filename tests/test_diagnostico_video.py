"""Passo 64: `diagnostico_video.py` mostra as faixas via ffprobe. Os testes
simulam o ffprobe (sem exigir FFmpeg nem vídeos reais)."""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import diagnostico_video  # noqa: E402


def test_sem_argumento_mostra_uso(capsys):
    assert diagnostico_video.main(["diagnostico_video.py"]) == 2
    assert "Uso" in capsys.readouterr().out


def test_mostra_as_faixas_do_video(capsys, monkeypatch):
    monkeypatch.setattr(diagnostico_video, "coletar_streams", lambda video: [
        {"index": 0, "codec_type": "video", "codec_name": "hevc",
         "start_time": "0.000000", "duration": "3600.500000",
         "r_frame_rate": "30000/1001", "avg_frame_rate": "29.97"},
        {"index": 1, "codec_type": "audio", "codec_name": "aac",
         "start_time": "0.229000", "duration": "3600.300000",
         "r_frame_rate": "0/0", "avg_frame_rate": "0/0"},
    ])
    assert diagnostico_video.main(["diagnostico_video.py", "live.mp4"]) == 0
    texto = capsys.readouterr().out
    assert "faixa 0 (video)" in texto
    assert "codec:          hevc" in texto
    assert "start_time:     0.000000" in texto
    assert "duration:       3600.500000" in texto
    assert "r_frame_rate:   30000/1001" in texto
    assert "avg_frame_rate: 29.97" in texto
    assert "faixa 1 (audio)" in texto
    texto2 = capsys.readouterr().out
    assert "codec_name" not in texto2  # mostra o valor, não o nome do campo


def test_camada_ausente_vira_traco(monkeypatch, capsys):
    monkeypatch.setattr(diagnostico_video, "coletar_streams", lambda video: [
        {"index": 0, "codec_type": "audio", "start_time": None,
         "duration": "N/A"},
    ])
    assert diagnostico_video.main(["diagnostico_video.py", "live.mp4"]) == 0
    texto = capsys.readouterr().out
    assert "start_time:     -" in texto
    assert "duration:       -" in texto