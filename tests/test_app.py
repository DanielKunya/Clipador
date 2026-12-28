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


# --- Passo 53: vídeo em processamento não abre revisão ao mesmo tempo ------

def _video_fake(tmp_path):
    video = tmp_path / "videos" / "clip.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"x")
    return video


def test_abrir_revisao_recusa_video_em_processamento(tmp_path, monkeypatch):
    import clipador.app as app
    video = _video_fake(tmp_path)
    chave = str(video.resolve())
    app._PROCESSANDO.add(chave)
    try:
        app._abrir_revisao(str(video))
    finally:
        app._PROCESSANDO.discard(chave)
    # Nada de nova revisão para o vídeo que está processando agora.
    assert chave not in app._REVISOES_ABERTAS


def test_processar_marca_o_video_e_libera_no_fim(tmp_path, monkeypatch):
    import clipador.app as app
    monkeypatch.chdir(tmp_path)
    video = _video_fake(tmp_path)
    chave = str(video.resolve())
    marcado_durante = []

    class FakeProcesso:
        def __init__(self):
            self.stdout = iter(["ok\n"])

        def wait(self):
            return 0

    def fake_popen(*args, **kwargs):
        # Consumido durante o processamento: o vídeo já deve estar marcado.
        marcado_durante.append(chave in app._PROCESSANDO)
        return FakeProcesso()

    monkeypatch.setattr(app.subprocess, "Popen", fake_popen)
    saidas = list(app._processar(str(video)))
    assert saidas  # transmitiu alguma coisa
    assert marcado_durante == [True]      # marcado enquanto processa
    assert chave not in app._PROCESSANDO  # liberado no fim


def test_processar_libera_o_video_se_popen_falhar(tmp_path, monkeypatch):
    import clipador.app as app
    monkeypatch.chdir(tmp_path)
    video = _video_fake(tmp_path)
    chave = str(video.resolve())

    def fake_popen(*args, **kwargs):
        raise OSError("nao conseguiu iniciar")

    monkeypatch.setattr(app.subprocess, "Popen", fake_popen)
    with pytest.raises(OSError):
        list(app._processar(str(video)))
    # O `finally` remove o vídeo mesmo quando o Popen falha.
    assert chave not in app._PROCESSANDO