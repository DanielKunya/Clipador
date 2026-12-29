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
    # Passo 55: três caixas (simples, crua, etapa) — sem subprocesso a crua é
    # vazia e as duas primeiras repetem o aviso.
    saidas = list(_processar(None))
    assert saidas == [("Escolha um vídeo primeiro.", "",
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
            self.pid = 4242  # Passo 55: o app guarda o pid para o Encerrar.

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


# --- Passo 55: log simples + completo e botão Encerrar ----------------------

def test_linha_simples_filtra_detalhes_tecnicos():
    from clipador.app import _linha_simples
    assert _linha_simples("=== audio ===") == "Rodando etapa: audio."
    assert _linha_simples("pulo audio (progresso.json marca como concluido)"
                          ).startswith("Etapa 'audio'")
    assert _linha_simples("ERRO na etapa audio de clip.mp4:").startswith("ERRO")
    assert _linha_simples("Abra o Ollama e tente de novo.") is not None
    # Detalhe técnico (traceback, caminho de arquivo, linha solta) fica fora.
    assert _linha_simples('  File "clipador/audio.py", line 10') is None
    assert _linha_simples("frame=  100 fps= 30 q=28.0") is None
    assert _linha_simples("") is None


def test_processar_grava_log_completo_e_caixa_simples(tmp_path, monkeypatch):
    import clipador.app as app
    monkeypatch.chdir(tmp_path)
    video = _video_fake(tmp_path)

    class FakeProcesso:
        def __init__(self):
            self.stdout = iter(["=== audio ===\n",
                                "linha tecnica do ffmpeg\n",
                                "ERRO na etapa audio de clip.mp4:\n"])
            self.pid = 1

        def wait(self):
            return 1

    monkeypatch.setattr(app.subprocess, "Popen",
                        lambda *a, **k: FakeProcesso())
    saidas = list(app._processar(str(video)))
    simples, cru, _etapa = saidas[-1]
    # Caixa simples: só etapas e erros, em linguagem simples.
    assert "Rodando etapa: audio." in simples
    assert "linha tecnica" not in simples
    assert "ERRO: main.py terminou com código 1." in simples
    # Caixa crua: tudo que o main.py imprimiu.
    assert "linha tecnica do ffmpeg" in cru
    # Log completo gravado em saida/<video>/processamento.log.
    caminho_log = tmp_path / "saida" / "clip" / "processamento.log"
    assert caminho_log.exists()
    assert "linha tecnica do ffmpeg" in caminho_log.read_text(encoding="utf-8")
    # O pid do processo fica registrado enquanto processa e some no fim.
    assert not app._PROCESSANDO_PIDS


def test_confirmar_encerrar_pede_confirmacao_so_com_processamento(monkeypatch):
    import clipador.app as app
    # Sem processamento: encerra direto, sem aviso de confirmação.
    encerrados = []
    monkeypatch.setattr(app, "_encerrar", lambda: encerrados.append(True))
    app._PROCESSANDO.clear()
    app._ENCERRAR_CONFIRMADO = False
    msg = app._confirmar_encerrar()
    assert encerrados == [True]
    assert msg == ""
    # Com processamento: o primeiro clique só pede confirmação...
    app._PROCESSANDO.add("algum/video.mp4")
    app._ENCERRAR_CONFIRMADO = False
    try:
        msg = app._confirmar_encerrar()
        assert encerrados == [True]          # ainda não encadou
        assert "de novo" in msg              # pede a confirmação
        assert app._ENCERRAR_CONFIRMADO is True
        # ...e o segundo clique encerra de verdade.
        app._confirmar_encerrar()
        assert encerrados == [True, True]
    finally:
        app._PROCESSANDO.discard("algum/video.mp4")
        app._ENCERRAR_CONFIRMADO = False


def test_encerrar_mata_processos_filhos_e_age_com_atraso(monkeypatch):
    import os
    import types
    import clipador.app as app

    # Passo 61: os dois caminhos são simulados (taskkill e os.kill) e o teste
    # verifica o que o sistema atual usa: taskkill no Windows, os.kill fora dele.
    chamados = []  # cada item: ("taskkill", cmd) ou ("kill", pid)
    timers = []
    saidas = []

    def falso_run(cmd, **kwargs):
        chamados.append(("taskkill", cmd))

    def falso_kill(pid, sinal):
        chamados.append(("kill", pid))

    class FalsoTimer:
        def __init__(self, intervalo, funcao):
            timers.append((intervalo, funcao))

        def start(self):
            pass

    monkeypatch.setattr(app.subprocess, "run", falso_run)
    monkeypatch.setattr(app.os, "kill", falso_kill)
    monkeypatch.setattr(app.threading, "Timer", FalsoTimer)
    monkeypatch.setattr(app.os, "_exit", lambda codigo: saidas.append(codigo))
    # Processamento em andamento + revisão aberta: os dois devem ser mortos.
    processo_revisao = types.SimpleNamespace(pid=777)
    app._PROCESSANDO.add("a.mp4")
    app._PROCESSANDO_PIDS["a.mp4"] = 111
    app._REVISOES_ABERTAS["b.mp4"] = (processo_revisao, 7869)
    try:
        app._encerrar()
    finally:
        app._PROCESSANDO.discard("a.mp4")
        app._PROCESSANDO_PIDS.pop("a.mp4", None)
        app._REVISOES_ABERTAS.pop("b.mp4", None)
    if os.name == "nt":
        # Windows: taskkill em cada pid, nenhum os.kill.
        assert all(tipo == "taskkill" for tipo, _ in chamados)
        pids_mortos = sorted(int(cmd[2]) for tipo, cmd in chamados)
        assert pids_mortos == [111, 777]
        for tipo, cmd in chamados:
            assert cmd[:2] == ["taskkill", "/PID"]
            assert cmd[3:] == ["/T", "/F"]
    else:
        # Outros sistemas: os.kill em cada pid, nenhum taskkill.
        assert all(tipo == "kill" for tipo, _ in chamados)
        assert sorted(pid for tipo, pid in chamados) == [111, 777]
    # Sai com 1 s de atraso (o lambda chama os._exit(0)).
    assert len(timers) == 1
    intervalo, funcao = timers[0]
    assert intervalo == 1.0
    funcao()
    assert saidas == [0]