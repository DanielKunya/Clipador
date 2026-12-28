"""Passo 56: miniatura não para o lote — erro em um corte avisa e segue; se a
fonte do Windows não existir, usa a fonte padrão do Pillow. O FFmpeg é
simulado com um fake que grava PNGs de verdade (cv2/imdecode precisa de
arquivo real), então estes testes não exigem FFmpeg nem GPU."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import clipador.miniatura as miniatura  # noqa: E402
from clipador.util import salvar_json  # noqa: E402


def _fake_run_gravando_png(cmd, *args, **kwargs):
    """Finge o ffmpeg do `_extrair_quadros`: grava um PNG cinza de 64x64 no
    destino (último argumento). Cinza 100 passa de BRILHO_MINIMO (40)."""
    from PIL import Image
    destino = Path(cmd[-1])
    Image.new("RGB", (64, 64), (100, 100, 100)).save(destino)
    return SimpleNamespace(returncode=0, stdout="", stderr="")


# --- isolamento por corte ----------------------------------------------------

def test_um_corte_com_erro_nao_para_os_outros(tmp_path, monkeypatch, capsys):
    # Passo 56: `executar` envolve cada corte em try/except — o corte 2 explode,
    # o 1 é gerado e o 3 (descartado) é pulado sem nem tentar.
    cortes = [
        {"id": 1, "status": "aprovado", "inicio": 0.0, "fim": 5.0},
        {"id": 2, "status": "aprovado", "inicio": 5.0, "fim": 10.0},
        {"id": 3, "status": "descartado", "inicio": 10.0, "fim": 15.0},
    ]
    salvar_json(tmp_path / "cortes.json", cortes)
    gerados = []

    def _fake_gerar_uma(video, pasta, corte):
        if corte["id"] == 2:
            raise RuntimeError("quadro corrompido")
        gerados.append(corte["id"])

    monkeypatch.setattr(miniatura, "gerar_uma", _fake_gerar_uma)
    miniatura.executar(tmp_path / "video.mp4", tmp_path)

    assert gerados == [1]
    saida = capsys.readouterr().out
    assert "AVISO: corte 2 sem miniatura: quadro corrompido" in saida
    assert "AVISO: corte 1" not in saida
    assert "AVISO: corte 3" not in saida


# --- fonte: fallback e truetype (exigem cv2, como o próprio módulo) ---------

def test_sem_fonte_usa_padrao_do_pillow_e_gera_miniatura(tmp_path, monkeypatch, capsys):
    pytest.importorskip("cv2")
    pytest.importorskip("PIL")
    # Passo 56: FONTE apontando para lugar nenhum (fora do Windows) cai para
    # ImageFont.load_default(64) em vez de parar o corte.
    monkeypatch.setattr(miniatura, "FONTE", str(tmp_path / "nao_existe.ttf"))
    monkeypatch.setattr(miniatura.subprocess, "run", _fake_run_gravando_png)

    cortes = [{"id": 1, "status": "aprovado", "inicio": 0.0, "fim": 10.0,
               "titulo": "gol do milhao"}]
    salvar_json(tmp_path / "cortes.json", cortes)
    miniatura.executar(tmp_path / "video.mp4", tmp_path)

    destino = tmp_path / "clipes" / "corte_001.jpg"
    assert destino.exists()
    from PIL import Image
    assert Image.open(destino).size == (miniatura.LARGURA, miniatura.ALTURA)
    assert "Miniatura do corte 1" in capsys.readouterr().out
    # Os quadros temporários deste corte foram apagados.
    assert list((tmp_path / "quadros").glob("q_*.png")) == []


def test_com_fonte_usa_truetype_da_impact(tmp_path, monkeypatch):
    pytest.importorskip("cv2")
    pytest.importorskip("PIL")
    # Passo 56: quando a fonte existe, o caminho continua sendo truetype.
    fonte = tmp_path / "fonte.ttf"
    fonte.write_text("fonte de mentira", encoding="utf-8")  # só precisa existir
    monkeypatch.setattr(miniatura, "FONTE", str(fonte))
    monkeypatch.setattr(miniatura.subprocess, "run", _fake_run_gravando_png)

    from PIL import ImageFont
    # Cria a fonte de volta ANTES do patch: `load_default` chama o próprio
    # `truetype` por dentro, então depois do patch ela entraria em loop.
    fonte_padrao = ImageFont.load_default(64)
    chamadas = []

    def _fake_truetype(*args, **kwargs):
        chamadas.append((str(args[0]), args[1] if len(args) > 1 else kwargs.get("size")))
        return fonte_padrao

    monkeypatch.setattr(ImageFont, "truetype", _fake_truetype)

    cortes = [{"id": 1, "status": "aprovado", "inicio": 0.0, "fim": 10.0,
               "titulo": "gol do milhao"}]
    salvar_json(tmp_path / "cortes.json", cortes)
    miniatura.executar(tmp_path / "video.mp4", tmp_path)

    assert chamadas == [(str(fonte), 64)]
    assert (tmp_path / "clipes" / "corte_001.jpg").exists()
