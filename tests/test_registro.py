"""Passo 79: escolher o arquivo — o seletor nativo registra o caminho em
`dados/videos.json` (o vídeo NUNCA é copiado) e as rotas aceitam o `id`
registrado. Sem pywebview a página usa a lista de `videos/` (rota que já
existia). Os testes isolam tudo em diretório temporário."""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from clipador import janela, servidor  # noqa: E402


@pytest.fixture
def tmp_dir(tmp_path, monkeypatch):
    """Diretório temporário com `videos/` vazio."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "videos").mkdir()
    return tmp_path


def _criar_video(tmp_path: Path, nome: str = "live.mp4") -> Path:
    video = tmp_path / "videos" / nome
    video.write_bytes(b"video falso")
    return video


# --- registro -----------------------------------------------------------------

def test_registrar_video_grava_registro_sem_copiar(tmp_path, tmp_dir):
    video = _criar_video(tmp_path)
    registro = servidor.registrar_video(video)
    assert registro["nome"] == "live.mp4"
    assert registro["caminho"] == str(video.resolve())
    assert registro["tem_cortes"] is False
    assert len(registro["id"]) == 12
    # O arquivo JSON existe e guarda o caminho absoluto.
    dados = servidor.ler_json(servidor.ARQUIVO_VIDEOS)
    assert dados == [{"id": registro["id"], "nome": "live.mp4",
                      "caminho": registro["caminho"]}]
    # NÃO copiou: nada novo em videos/ além do original.
    assert [p.name for p in (tmp_path / "videos").iterdir()] == ["live.mp4"]


def test_registrar_video_repetido_devolve_o_mesmo_id(tmp_path, tmp_dir):
    video = _criar_video(tmp_path)
    primeiro = servidor.registrar_video(video)
    segundo = servidor.registrar_video(str(video))
    assert primeiro == segundo
    dados = servidor.ler_json(servidor.ARQUIVO_VIDEOS)
    assert len(dados) == 1


def test_registrar_video_tem_cortes_quando_existe(tmp_path, tmp_dir):
    video = _criar_video(tmp_path)
    pasta = servidor.pasta_do_video(video)
    servidor.salvar_json(pasta / "cortes.json",
                         [{"id": 1, "inicio": 0, "fim": 10}])
    registro = servidor.registrar_video(video)
    assert registro["tem_cortes"] is True


def test_registrar_video_invalido_levanta_value_error(tmp_path, tmp_dir):
    # Extensão fora de main.EXTENSOES.
    ruim = tmp_path / "videos" / "nota.txt"
    ruim.write_text("oi")
    with pytest.raises(ValueError):
        servidor.registrar_video(ruim)
    # Arquivo que não existe.
    with pytest.raises(ValueError):
        servidor.registrar_video(tmp_path / "videos" / "sumiu.mp4")


# --- rotas resolvem pelo registro ---------------------------------------------

def test_rota_aceita_id_registrado(tmp_path, tmp_dir):
    video = _criar_video(tmp_path)
    registro = servidor.registrar_video(video)
    with TestClient(servidor.criar_app()) as cliente:
        resposta = cliente.get(f"/api/videos/{registro['id']}/cortes")
        assert resposta.status_code == 200
        assert resposta.json() == []


def test_rota_aceita_nome_registrado_fora_de_videos(tmp_path, tmp_dir):
    # Vídeo em outra pasta (fora de videos/): só o registro resolve.
    video = tmp_path / "lives" / "outro.mp4"
    video.parent.mkdir()
    video.write_bytes(b"x")
    registro = servidor.registrar_video(video)
    with TestClient(servidor.criar_app()) as cliente:
        resposta = cliente.get(f"/api/videos/{registro['nome']}/cortes")
        assert resposta.status_code == 200
        # E também pelo id:
        assert cliente.get(f"/api/videos/{registro['id']}/cortes").status_code == 200


def test_rota_da_404_quando_arquivo_registrado_sumiu(tmp_path, tmp_dir):
    video = _criar_video(tmp_path)
    registro = servidor.registrar_video(video)
    video.unlink()
    with TestClient(servidor.criar_app()) as cliente:
        assert cliente.get(f"/api/videos/{registro['id']}/cortes").status_code == 404


def test_rota_mantem_fallback_para_videos_pasta(tmp_path, tmp_dir):
    # Sem registro: o comportamento antigo (videos/{nome}) continua valendo.
    _criar_video(tmp_path, "antigo.mp4")
    with TestClient(servidor.criar_app()) as cliente:
        assert cliente.get("/api/videos/antigo.mp4/cortes").status_code == 200
        assert cliente.get("/api/videos/nao-existe.mp4/cortes").status_code == 404


def test_registro_corrompido_nao_quebra_as_rotas(tmp_path, tmp_dir):
    servidor.PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    servidor.ARQUIVO_VIDEOS.write_text("{ isso não é json", encoding="utf-8")
    _criar_video(tmp_path, "ok.mp4")
    with TestClient(servidor.criar_app()) as cliente:
        assert cliente.get("/api/videos").status_code == 200
        assert cliente.get("/api/videos/ok.mp4/cortes").status_code == 200


# --- ApiNativa (js_api do pywebview) ------------------------------------------

def test_escolher_arquivo_cancelado(tmp_path, tmp_dir, monkeypatch):
    api = janela.ApiNativa()
    monkeypatch.setattr(api, "_perguntar_arquivo", lambda: None)
    assert api.escolher_arquivo() == {"escolheu": False}


def test_escolher_arquivo_registra_o_escolhido(tmp_path, tmp_dir, monkeypatch):
    video = _criar_video(tmp_path, "escolhido.mp4")
    api = janela.ApiNativa()
    monkeypatch.setattr(api, "_perguntar_arquivo", lambda: str(video))
    resultado = api.escolher_arquivo()
    assert resultado["escolheu"] is True
    assert resultado["nome"] == "escolhido.mp4"
    assert resultado["caminho"] == str(video.resolve())
    # Registrado em dados/videos.json (e nada copiado).
    dados = servidor.ler_json(servidor.ARQUIVO_VIDEOS)
    assert len(dados) == 1
    assert [p.name for p in (tmp_path / "videos").iterdir()] == ["escolhido.mp4"]


def test_escolher_arquivo_invalido_vira_cancelado(tmp_path, tmp_dir, monkeypatch):
    api = janela.ApiNativa()
    monkeypatch.setattr(api, "_perguntar_arquivo",
                        lambda: str(tmp_path / "videos" / "nota.txt"))
    (tmp_path / "videos" / "nota.txt").write_text("oi")
    assert api.escolher_arquivo() == {"escolheu": False}


def test_abrir_janela_passa_js_api(monkeypatch):
    # Passo 79: a janela pywebview recebe a ApiNativa como js_api.
    import types
    eventos = []

    class _ServidorFalso:
        should_exit = False

    class _ThreadFalso:
        def join(self, timeout=None):
            pass

    mod = types.ModuleType("webview")

    def criar_janela(titulo, url, **kw):
        eventos.append((titulo, url, kw.get("maximized"), kw.get("js_api")))
        return object()  # janela falsa

    mod.create_window = criar_janela
    mod.start = lambda *a, **kw: eventos.append(("start",))
    monkeypatch.setitem(sys.modules, "webview", mod)
    monkeypatch.setattr(janela, "subir_servidor",
                        lambda porta: (_ServidorFalso(), _ThreadFalso()))
    monkeypatch.setattr(janela, "_esperar_responder",
                        lambda porta, timeout=10.0: True)
    monkeypatch.setattr(janela, "_matar_processos", lambda: None)
    monkeypatch.setattr(janela.os, "_exit", lambda codigo: None)
    janela.abrir_janela()
    titulo, url, maximized, js_api = eventos[0]
    assert titulo == "Clipador"
    assert maximized is True
    assert isinstance(js_api, janela.ApiNativa)
    # A ApiNativa fica sabendo a janela (para o create_file_dialog do pywebview).
    assert js_api.janela is not None