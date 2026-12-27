"""Passo 38: app Gradio sem terminal (lista de vídeos e etapa atual)."""

import json
from pathlib import Path

import pytest

pytest.importorskip("gradio")

from clipador.app import _etapa_de, _processar, _texto_etapa, _videos  # noqa: E402
from clipador.app import construir_app  # noqa: E402


@pytest.fixture
def videos_tmp(tmp_path, monkeypatch):
    """Pasta `videos/` temporária com arquivos de extensão variada."""
    pasta = tmp_path / "videos"
    pasta.mkdir()
    (pasta / "a.mp4").write_bytes(b"x")
    (pasta / "b.mkv").write_bytes(b"x")
    (pasta / "c.mov").write_bytes(b"x")
    (pasta / "d.txt").write_text("nao eh video")
    import clipador.app as app
    monkeypatch.setattr(app, "PASTA_VIDEOS", pasta)
    return pasta


def test_videos_lista_so_extensoes_de_video(videos_tmp):
    caminhos = _videos()
    assert [Path(c).name for c in caminhos] == ["a.mp4", "b.mkv", "c.mov"]


def test_videos_sem_pasta_devolve_lista_vazia(tmp_path, monkeypatch):
    import clipador.app as app
    monkeypatch.setattr(app, "PASTA_VIDEOS", tmp_path / "nao_existe")
    assert _videos() == []


def test_texto_etapa_video_inexistente(tmp_path):
    texto = _texto_etapa(tmp_path / "nao_existe.mp4")
    assert "não encontrado" in texto


def test_texto_etapa_sem_progresso(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video = tmp_path / "videos" / "clip.mp4"
    video.parent.mkdir()
    video.write_bytes(b"x")
    texto = _texto_etapa(video)
    assert "Etapa atual: audio" in texto
    assert "Concluídas: 0/9" in texto


def test_texto_etapa_parcial(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video = tmp_path / "videos" / "clip.mp4"
    video.parent.mkdir()
    video.write_bytes(b"x")
    pasta_saida = tmp_path / "saida" / "clip"
    pasta_saida.mkdir(parents=True)
    (pasta_saida / "progresso.json").write_text(
        json.dumps({"audio": "concluido"}), encoding="utf-8")
    texto = _texto_etapa(video)
    assert "Etapa atual: transcrever" in texto
    assert "Concluídas: 1/9 (audio)" in texto


def test_texto_etapa_concluido(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video = tmp_path / "videos" / "clip.mp4"
    video.parent.mkdir()
    video.write_bytes(b"x")
    pasta_saida = tmp_path / "saida" / "clip"
    pasta_saida.mkdir(parents=True)
    (pasta_saida / "concluido.txt").write_text("ok", encoding="utf-8")
    texto = _texto_etapa(video)
    assert "Todas as etapas concluídas" in texto


def test_processar_sem_video_nao_roda_nada():
    # Generator sem subprocesso: só avisa que precisa escolher um vídeo.
    saidas = list(_processar(None))
    assert saidas == [("Escolha um vídeo primeiro.",
                       "Escolha um vídeo primeiro.")]


def test_construir_app_monta_sem_erro():
    # A interface inteira (dropdown, botões, textos) é construída sem launch.
    demo = construir_app()
    assert demo is not None