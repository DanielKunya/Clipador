"""Passo 66: servidor local (FastAPI) — vídeos, cortes, transcrição,
corte manual e validações. Passo 67: mídia com Range, proxy 720p e onda.
Os testes rodam sem FFmpeg: a duração vem do `transcricao.json` de cada
vídeo falso."""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from clipador import cortar, legendas, servidor  # noqa: E402
from clipador.util import ler_json, salvar_json  # noqa: E402

DURACAO_FAKE = 100.0

CORTES_FAKE = [
    {"id": 1, "inicio": 10.0, "fim": 40.0, "nota": 8, "motivo": "engraçado",
     "status": "pendente", "arquivo": None, "titulo": None, "descricao": None,
     "tags": []},
    {"id": 2, "inicio": 50.0, "fim": 80.0, "nota": 10, "motivo": "grito",
     "status": "aprovado", "origem": "manual", "arquivo": None,
     "titulo": None, "descricao": None, "tags": [],
     "avaliado_em": "2026-01-01T00:00:00"},
]


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    """Isola o teste num diretório temporário com um vídeo falso de 100 s."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / "teste.mp4").write_bytes(b"video falso")
    pasta = tmp_path / "saida" / "teste"
    pasta.mkdir(parents=True)
    salvar_json(pasta / "transcricao.json",
                {"duracao": DURACAO_FAKE,
                 "segmentos": [{"inicio": 10.0, "fim": 20.0,
                                "texto": "ola tudo bem"}]})
    salvar_json(pasta / "cortes.json", CORTES_FAKE)
    app = servidor.criar_app()
    with TestClient(app) as client:
        yield client


def _cortes(tmp_path):
    return ler_json(tmp_path / "saida" / "teste" / "cortes.json")


def test_lista_videos(cliente, tmp_path):
    resposta = cliente.get("/api/videos")
    assert resposta.status_code == 200
    videos = resposta.json()
    assert len(videos) == 1
    video = videos[0]
    assert video["nome"] == "teste.mp4"
    assert video["duracao"] == DURACAO_FAKE
    # Sem progresso.json: tudo pendente, etapa atual é a primeira.
    assert video["etapa"] == main.ETAPAS[0]
    assert video["cortes"] == 2


def test_lista_videos_etapa_avanca_com_progresso(cliente, tmp_path):
    salvar_json(tmp_path / "saida" / "teste" / "progresso.json",
                {"audio": "concluido", "transcrever": "concluido"})
    videos = cliente.get("/api/videos").json()
    assert videos[0]["etapa"] == "eventos"


def test_get_cortes_e_transcricao(cliente):
    cortes = cliente.get("/api/videos/teste.mp4/cortes").json()
    assert [c["id"] for c in cortes] == [1, 2]
    transcricao = cliente.get("/api/videos/teste.mp4/transcricao").json()
    assert transcricao["duracao"] == DURACAO_FAKE
    assert transcricao["segmentos"][0]["texto"] == "ola tudo bem"


def test_nome_invalido_devolve_404(cliente):
    assert cliente.get("/api/videos/nao_existe.mp4/cortes").status_code == 404
    assert cliente.get("/api/videos/outra.txt/cortes").status_code == 404


def test_patch_tempos_primeira_vez_grava_originais_da_ia(cliente, tmp_path):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"inicio": 12.0, "fim": 45.0})
    assert resposta.status_code == 200
    corte = resposta.json()
    assert corte["inicio"] == 12.0
    assert corte["fim"] == 45.0
    # Passo 44: primeira mudança grava os tempos originais da IA.
    assert corte["inicio_ia"] == 10.0
    assert corte["fim_ia"] == 40.0
    assert corte["ajustado_manualmente"] is True
    # E ficou gravado em cortes.json.
    salvo = _cortes(tmp_path)[0]
    assert salvo["inicio"] == 12.0 and salvo["ajustado_manualmente"] is True


def test_patch_tempos_dentro_da_tolerancia_nao_muda_nada(cliente, tmp_path):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"inicio": 10.01, "fim": 40.0})
    assert resposta.status_code == 200
    corte = resposta.json()
    assert corte["inicio"] == 10.0
    assert "inicio_ia" not in corte
    assert "ajustado_manualmente" not in corte


@pytest.mark.parametrize("corpo", [
    {"inicio": 90.0, "fim": 120.0},          # passa do fim do vídeo
    {"inicio": 10.0, "fim": 12.0},           # curto demais (2 s)
    {"inicio": 10.0, "fim": 300.0},          # longo demais
    {"inicio": 40.0, "fim": 40.0},           # início == fim
    {"inicio": -5.0, "fim": 20.0},           # início negativo
])
def test_patch_tempos_invalidos(cliente, corpo):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1", json=corpo)
    assert resposta.status_code == 422


def test_patch_status_aprovar_salva_categoria_e_limpa_descarte(cliente, tmp_path):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"status": "aprovado",
                                   "categoria": "interessante",
                                   "motivo_descarte": "repetido"})
    assert resposta.status_code == 200
    corte = resposta.json()
    assert corte["status"] == "aprovado"
    assert corte["categoria"] == "interessante"
    # Passo 51: aprovar remove os campos de descarte.
    assert "motivo_descarte" not in corte
    assert "avaliado_em" in corte


def test_patch_descartar_com_outro_guarda_texto(cliente):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"status": "descartado",
                                   "motivo_descarte": "outro",
                                   "motivo_texto": " já vi esse jogo"})
    assert resposta.status_code == 200
    corte = resposta.json()
    assert corte["status"] == "descartado"
    assert corte["motivo_descarte"] == "outro"
    # O texto é gravado sem as bordas (mesma regra da revisão Gradio).
    assert corte["motivo_texto"] == "já vi esse jogo"


def test_patch_descartar_sem_motivo_e_permitido(cliente):
    # Passo 77: descartar não exige mais motivo; a lista fixa foi removida.
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"status": "descartado"})
    assert resposta.status_code == 200
    assert resposta.json()["status"] == "descartado"


def test_patch_categoria_invalida_devolve_422(cliente):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"categoria": "engracadinho"})
    assert resposta.status_code == 422


def test_patch_status_invalido_devolve_422(cliente):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"status": "talvez"})
    assert resposta.status_code == 422


def test_patch_motivo_usuario_aprovar_e_descartar(cliente):
    # Passo 77: motivo escrito vale para aprovar E para desaprovar; o `motivo`
    # da IA nunca é sobrescrito.
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"status": "aprovado",
                                   "motivo_usuario": "  muito engraçado  "})
    assert resposta.status_code == 200
    corte = resposta.json()
    assert corte["motivo_usuario"] == "muito engraçado"
    assert corte["motivo"] == "engraçado"
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"status": "descartado",
                                   "motivo_usuario": "longo demais"})
    assert resposta.json()["motivo_usuario"] == "longo demais"


def test_patch_motivo_usuario_vazio_remove_o_campo(cliente):
    cliente.patch("/api/videos/teste.mp4/cortes/1",
                  json={"motivo_usuario": "algum motivo"})
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"motivo_usuario": "   "})
    assert "motivo_usuario" not in resposta.json()


def test_patch_marcas_salva_e_valida(cliente):
    # Passo 77: marcas aceitam "engracado" e/ou "interessante".
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"marcas": ["engracado", "interessante"]})
    assert resposta.status_code == 200
    assert resposta.json()["marcas"] == ["engracado", "interessante"]
    invalida = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"marcas": ["engracadinho"]})
    assert invalida.status_code == 422


def test_patch_marcas_lista_vazia_remove_o_campo(cliente):
    cliente.patch("/api/videos/teste.mp4/cortes/1",
                  json={"marcas": ["interessante"]})
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"marcas": []})
    assert "marcas" not in resposta.json()


def test_patch_textos_marca_editados_e_grava_txt(cliente, tmp_path):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/1",
                             json={"titulo": "Meu título",
                                   "descricao": "Minha descrição",
                                   "tags": ["clipador", "ktv"]})
    assert resposta.status_code == 200
    corte = resposta.json()
    assert corte["titulo"] == "Meu título"
    assert corte["textos_editados"] is True
    assert corte["tags"] == ["clipador", "ktv"]
    # Passo 54: o texto também vai para clipes/corte_XXX.txt.
    txt = (tmp_path / "saida" / "teste" / "clipes" / "corte_001.txt").read_text(
        encoding="utf-8")
    assert "Meu título" in txt and "#ktv" in txt


def test_patch_corte_inexistente_devolve_404(cliente):
    resposta = cliente.patch("/api/videos/teste.mp4/cortes/99",
                             json={"status": "aprovado"})
    assert resposta.status_code == 404


def test_post_corte_manual(cliente, tmp_path):
    resposta = cliente.post("/api/videos/teste.mp4/cortes",
                            json={"inicio": 60.0, "fim": 90.0})
    assert resposta.status_code == 201
    corte = resposta.json()
    assert corte["id"] == 3
    assert corte["origem"] == "manual"
    assert corte["nota"] == 10
    assert corte["status"] == "aprovado"
    assert corte["arquivo"] is None
    assert len(_cortes(tmp_path)) == 3


@pytest.mark.parametrize("corpo", [
    {"inicio": 95.0, "fim": 105.0},   # passa do fim do vídeo
    {"inicio": 10.0, "fim": 12.0},    # curto demais
    {"inicio": 30.0, "fim": 250.0},   # longo demais
])
def test_post_manual_invalido_devolve_422(cliente, tmp_path, corpo):
    resposta = cliente.post("/api/videos/teste.mp4/cortes", json=corpo)
    assert resposta.status_code == 422
    # Nada foi gravado.
    assert len(_cortes(tmp_path)) == 2


def test_delete_so_apaga_corte_manual(cliente, tmp_path):
    # Corte da IA: 403.
    resposta = cliente.delete("/api/videos/teste.mp4/cortes/1")
    assert resposta.status_code == 403
    # Manual: apaga e grava.
    resposta = cliente.delete("/api/videos/teste.mp4/cortes/2")
    assert resposta.status_code == 200
    assert [c["id"] for c in _cortes(tmp_path)] == [1]


def test_delete_corte_inexistente_devolve_404(cliente):
    assert cliente.delete("/api/videos/teste.mp4/cortes/99").status_code == 404


def test_servidor_so_em_127001():
    # Passo 66: o servidor nunca sobe em outra interface.
    import inspect
    fonte = inspect.getsource(servidor.iniciar)
    assert 'host="127.0.0.1"' in fonte


def test_trava_e_um_lock():
    assert isinstance(servidor._TRAVA, type(threading.Lock()))


# ---------------------------------------------------------------- Passo 67


def _gravar_wav(caminho: Path, segundos: float = 1.0, taxa: int = 16000):
    """Grava um WAV mudo na metade e no máximo na outra (para testar a onda)."""
    import array
    import wave
    n = int(taxa * segundos)
    metade = n // 2
    amostras = array.array("h", bytes(2 * metade))
    amostras.extend(array.array("h", [32767] * (n - metade)))
    with wave.open(str(caminho), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(taxa)
        wav.writeframes(amostras.tobytes())


def test_midia_com_range_devolve_206(cliente, monkeypatch):
    monkeypatch.setattr(servidor, "_codec_e_navegavel", lambda video: True)
    resposta = cliente.get("/api/videos/teste.mp4/midia",
                           headers={"Range": "bytes=0-4"})
    assert resposta.status_code == 206
    assert resposta.headers["content-range"] == "bytes 0-4/11"
    assert resposta.content == b"video"


def test_midia_serve_o_original_quando_codec_ok(cliente, monkeypatch):
    monkeypatch.setattr(servidor, "_codec_e_navegavel", lambda video: True)
    resposta = cliente.get("/api/videos/teste.mp4/midia")
    assert resposta.status_code == 200
    assert resposta.content == b"video falso"


def test_midia_gera_proxy_720p_quando_codec_ruim(cliente, tmp_path, monkeypatch):
    monkeypatch.setattr(servidor, "_codec_e_navegavel", lambda video: False)
    monkeypatch.setattr(servidor.audio, "faixas_a_usar", lambda video: [0])
    chamadas = []

    def falso_ffmpeg(args, **kwargs):
        chamadas.append(args)
        Path(args[-1]).write_bytes(b"proxy falso")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(servidor.subprocess, "run", falso_ffmpeg)
    resposta = cliente.get("/api/videos/teste.mp4/midia")
    assert resposta.status_code == 200
    assert resposta.content == b"proxy falso"
    assert (tmp_path / "saida" / "teste" / "proxy.mp4").is_file()
    args = chamadas[0]
    assert "scale=-2:720" in args
    # Passo 64: o mesmo filtro de áudio do audio.py.
    assert "aresample=async=1:first_pts=0" in args
    assert "libx264" in args and "aac" in args
    # Gerado uma única vez: a próxima resposta usa o proxy salvo.
    cliente.get("/api/videos/teste.mp4/midia")
    assert len(chamadas) == 1


def test_codec_check_aceita_h264_aac_em_mp4(monkeypatch):
    info = {"format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
            "streams": [{"codec_type": "video", "codec_name": "h264"},
                        {"codec_type": "audio", "codec_name": "aac"}]}

    def falso_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, json.dumps(info), "")

    monkeypatch.setattr(servidor.subprocess, "run", falso_run)
    assert servidor._codec_e_navegavel(Path("videos/teste.mp4")) is True


def test_codec_check_rejeita_mkv_e_hevc(monkeypatch):
    cases = [
        # MKV com H.264/AAC: o navegador não toca, precisa de proxy.
        ({"format": {"format_name": "matroska,webm"},
          "streams": [{"codec_type": "video", "codec_name": "h264"},
                      {"codec_type": "audio", "codec_name": "aac"}]}, False),
        # MP4 com HEVC: também precisa de proxy.
        ({"format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
          "streams": [{"codec_type": "video", "codec_name": "hevc"},
                      {"codec_type": "audio", "codec_name": "aac"}]}, False),
    ]
    for info, esperado in cases:
        def falso_run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, json.dumps(info), "")
        monkeypatch.setattr(servidor.subprocess, "run", falso_run)
        assert servidor._codec_e_navegavel(Path("videos/x.mp4")) is esperado


def test_onda_um_pico_a_cada_01s(cliente, tmp_path):
    _gravar_wav(tmp_path / "saida" / "teste" / "audio.wav")
    resposta = cliente.get("/api/videos/teste.mp4/onda")
    assert resposta.status_code == 200
    picos = resposta.json()
    assert len(picos) == 10  # 1 segundo / 0,1 s
    assert picos[0] == 0.0
    assert picos[-1] == 1.0
    # Salvo em picos.json para as próximas vezes.
    assert ler_json(tmp_path / "saida" / "teste" / "picos.json") == picos


def test_onda_usa_o_cache_picos_json(cliente, tmp_path):
    _gravar_wav(tmp_path / "saida" / "teste" / "audio.wav")
    primeiro = cliente.get("/api/videos/teste.mp4/onda").json()
    # Sem o audio.wav, só o cache responde — prova que não recalcula.
    (tmp_path / "saida" / "teste" / "audio.wav").unlink()
    segundo = cliente.get("/api/videos/teste.mp4/onda").json()
    assert segundo == primeiro


def test_onda_sem_audio_devolve_404(cliente):
    assert cliente.get("/api/videos/teste.mp4/onda").status_code == 404


# ---------------------------------------------------------------- Passo 68


def test_pagina_e_assets_web_sao_servidos(cliente):
    pagina = cliente.get("/")
    assert pagina.status_code == 200
    assert "estilo.css" in pagina.text and "app.js" in pagina.text
    css = cliente.get("/web/estilo.css")
    assert css.status_code == 200
    js = cliente.get("/web/app.js")
    assert js.status_code == 200
    # innerHTML nunca é usado (regra do projeto).
    assert "innerHTML" not in js.text


# ---------------------------------------------------------------- Passo 69


def test_legendas_devolve_grupos_prontos(cliente, tmp_path):
    salvar_json(tmp_path / "saida" / "teste" / "transcricao.json",
                {"duracao": DURACAO_FAKE,
                 "segmentos": [
                     {"inicio": 0.0, "fim": 6.0, "texto": "ola mundo tudo bem",
                      "palavras": [
                          {"inicio": 1.0, "fim": 1.3, "palavra": "ola"},
                          {"inicio": 1.5, "fim": 1.9, "palavra": "mundo"},
                          {"inicio": 5.0, "fim": 5.4, "palavra": "tudo"},
                          {"inicio": 5.6, "fim": 5.9, "palavra": "bem"}]}]})
    grupos = cliente.get("/api/videos/teste.mp4/legendas").json()
    # PAUSA_LEGENDA = 0,8 s: a pausa de 3,1 s entre "mundo" e "tudo" abre
    # grupo novo; as pausas de 0,2 s dentro de cada grupo não abrem.
    assert len(grupos) == 2
    # Passo 46: todas as palavras em maiúsculas.
    assert grupos[0] == [{"inicio": 1.0, "fim": 1.3, "palavra": "OLA"},
                         {"inicio": 1.5, "fim": 1.9, "palavra": "MUNDO"}]
    assert grupos[1] == [{"inicio": 5.0, "fim": 5.4, "palavra": "TUDO"},
                         {"inicio": 5.6, "fim": 5.9, "palavra": "BEM"}]


def test_legendas_sem_transcricao_devolve_lista_vazia(cliente, tmp_path):
    (tmp_path / "saida" / "teste" / "transcricao.json").unlink()
    assert cliente.get("/api/videos/teste.mp4/legendas").json() == []


# ---------------------------------------------------------------- Passo 70


def test_linha_do_tempo_do_vod_esta_na_pagina(cliente):
    # Passo 70 é só cliente: o canvas do VOD inteiro precisa estar no HTML e
    # o app.js precisa ter a rotina de desenho (sem innerHTML, regra do projeto).
    pagina = cliente.get("/").text
    assert 'id="timeline-vod"' in pagina
    js = cliente.get("/web/app.js").text
    assert "desenharLinhaDoTempo" in js
    assert "CORES_BLOCO" in js
    assert "innerHTML" not in js


# ---------------------------------------------------------------- Passo 71


def test_eventos_sem_arquivo_devolve_lista_vazia(cliente):
    # O fixture não cria eventos.json: a rota responde [] sem quebrar.
    assert cliente.get("/api/videos/teste.mp4/eventos").json() == []


def test_eventos_devolve_o_conteudo_do_arquivo(cliente, tmp_path):
    eventos = [{"inicio": 10.0, "fim": 12.5, "tipo": "RISADA"},
               {"inicio": 40.0, "fim": 41.2, "tipo": "GRITO"}]
    salvar_json(tmp_path / "saida" / "teste" / "eventos.json", eventos)
    assert cliente.get("/api/videos/teste.mp4/eventos").json() == eventos


def test_pagina_tem_a_linha_ampliada_e_os_botoes(cliente):
    # Passo 71 é maior parte cliente: canvas da linha ampliada, botões de
    # "Novo clipe" e "Voltar aos tempos da IA" no HTML.
    pagina = cliente.get("/").text
    assert 'id="timeline-zoom"' in pagina
    assert 'id="btn-novo-clipe"' in pagina
    assert 'id="btn-ia"' in pagina
    js = cliente.get("/web/app.js").text
    assert "desenharZoom" in js
    assert "configurarLinhaAmpliada" in js
    assert "criarCortePeloArrasto" in js
    # Regra do projeto: texto da IA só entra via textContent.
    assert "innerHTML" not in js


# ---------------------------------------------------------------- Passo 72


def _transcricao_com_palavras(tmp_path):
    """Transcrição com palavras no segmento (como depois da transcrição)."""
    salvar_json(tmp_path / "saida" / "teste" / "transcricao.json",
                {"duracao": DURACAO_FAKE,
                 "segmentos": [{"inicio": 10.0, "fim": 20.0,
                                "texto": "ola tudo bem",
                                "palavras": [{"inicio": 10.0, "fim": 13.0,
                                              "palavra": "ola"},
                                             {"inicio": 13.0, "fim": 16.0,
                                              "palavra": "tudo"},
                                             {"inicio": 16.0, "fim": 20.0,
                                              "palavra": "bem"}]}]})


def test_patch_fala_corrige_texto_e_palavras(cliente, tmp_path):
    _transcricao_com_palavras(tmp_path)
    resposta = cliente.patch("/api/videos/teste.mp4/falas/0",
                             json={"texto": "oi gente toda"})
    assert resposta.status_code == 200
    seg = resposta.json()["segmento"]
    assert seg["texto"] == "oi gente toda"
    # Palavras recriadas: uma por palavra nova, tempo dentro do segmento.
    palavras = seg["palavras"]
    assert [p["palavra"].strip() for p in palavras] == ["oi", "gente", "toda"]
    assert palavras[0]["inicio"] == 10.0
    assert palavras[-1]["fim"] == 20.0
    for anterior, seguinte in zip(palavras, palavras[1:]):
        assert seguinte["inicio"] >= anterior["inicio"]
    # E ficou gravado em transcricao.json.
    salvo = ler_json(tmp_path / "saida" / "teste" / "transcricao.json")
    assert salvo["segmentos"][0]["texto"] == "oi gente toda"


def test_patch_fala_com_mesmo_texto_nao_grava(cliente, tmp_path):
    _transcricao_com_palavras(tmp_path)
    caminho = tmp_path / "saida" / "teste" / "transcricao.json"
    antes = caminho.read_text(encoding="utf-8")
    resposta = cliente.patch("/api/videos/teste.mp4/falas/0",
                             json={"texto": "  ola tudo bem  "})
    assert resposta.status_code == 200
    # Mesmo texto (só com espaços a mais): o arquivo não é reescrito.
    assert caminho.read_text(encoding="utf-8") == antes


def test_patch_fala_fora_da_transcricao_devolve_404(cliente, tmp_path):
    _transcricao_com_palavras(tmp_path)
    corpo = {"texto": "qualquer"}
    assert cliente.patch("/api/videos/teste.mp4/falas/9",
                         json=corpo).status_code == 404
    assert cliente.patch("/api/videos/teste.mp4/falas/-1",
                         json=corpo).status_code == 404


def test_patch_fala_sem_transcricao_devolve_404(cliente, tmp_path):
    (tmp_path / "saida" / "teste" / "transcricao.json").unlink()
    resposta = cliente.patch("/api/videos/teste.mp4/falas/0",
                             json={"texto": "qualquer"})
    assert resposta.status_code == 404


class _RespostaFalsa:
    """No lugar da resposta da IA (mesmos atributos que `Resposta`)."""
    titulo = "Titulo da IA"
    descricao = "Descricao da IA"
    tags = ["tag1", "tag2"]


def test_gerar_textos_preenche_campos_e_grava_txt(cliente, tmp_path, monkeypatch):
    from clipador import textos
    monkeypatch.setattr(textos, "gerar_para_corte",
                        lambda corte, transcricao: _RespostaFalsa())
    resposta = cliente.post("/api/videos/teste.mp4/gerar-textos?corte_id=1")
    assert resposta.status_code == 200
    corte = resposta.json()
    assert corte["titulo"] == "Titulo da IA"
    assert corte["descricao"] == "Descricao da IA"
    assert corte["tags"] == ["tag1", "tag2"]
    # Ficou gravado em cortes.json e em clipes/corte_001.txt.
    assert _cortes(tmp_path)[0]["titulo"] == "Titulo da IA"
    assert (tmp_path / "saida" / "teste" / "clipes" / "corte_001.txt").exists()


def test_gerar_textos_em_corte_manual_devolve_400(cliente):
    # Corte manual (id 2 do fixture): o detail manda digitar na mão.
    resposta = cliente.post("/api/videos/teste.mp4/gerar-textos?corte_id=2")
    assert resposta.status_code == 400
    assert "manuais" in resposta.json()["detail"]


def test_gerar_textos_sem_falas_devolve_400(cliente, monkeypatch):
    from clipador import textos

    def sem_falas(corte, transcricao):
        raise ValueError("o corte não tem falas.")

    monkeypatch.setattr(textos, "gerar_para_corte", sem_falas)
    resposta = cliente.post("/api/videos/teste.mp4/gerar-textos?corte_id=1")
    assert resposta.status_code == 400
    assert "Textos não gerados" in resposta.json()["detail"]


def test_gerar_textos_com_ollama_fechado_devolve_502(cliente, monkeypatch):
    from clipador import textos

    def falhou(corte, transcricao):
        raise RuntimeError("ConnectionError")

    monkeypatch.setattr(textos, "gerar_para_corte", falhou)
    resposta = cliente.post("/api/videos/teste.mp4/gerar-textos?corte_id=1")
    assert resposta.status_code == 502
    assert "Ollama" in resposta.json()["detail"]


def test_gerar_textos_corte_inexistente_devolve_404(cliente):
    resposta = cliente.post("/api/videos/teste.mp4/gerar-textos?corte_id=99")
    assert resposta.status_code == 404


def test_pagina_tem_paineis_de_decisao_textos_e_falas(cliente):
    # Passo 72 é maior parte cliente: os painéis ficam no HTML e as rotinas
    # no app.js (só textContent, regra do projeto).
    pagina = cliente.get("/").text
    for id_ in ["painel-decisao", "painel-textos", "area-falas",
                "lista-falas", "btn-aprovar", "btn-descartar", "sel-motivo",
                "btn-gerar-textos", "btn-copiar", "btn-comecar-aqui",
                "btn-terminar-aqui", "btn-proximo"]:
        assert f'id="{id_}"' in pagina
    js = cliente.get("/web/app.js").text
    for nome in ["renderizarFalas", "editarFala", "atualizarPaineis",
                 "configurarPaineis", "configurarAtalhos", "proximoPendente"]:
        assert nome in js
    assert "innerHTML" not in js


# ---------------------------------------------------------------- Passo 73


class PopenFalso:
    """Substitui subprocess.Popen sem executar nada: `codigo` é o que `poll()`
    devolve (None = ainda rodando; inteiro = já terminou com esse código)."""

    ultima = None  # instância mais recente (para inspecionar args/env)

    def __init__(self, args, stdout=None, stderr=None, env=None):
        self.args = args
        self.env = env
        self.codigo = None
        PopenFalso.ultima = self

    def poll(self):
        return self.codigo

    def wait(self):
        return self.codigo


@pytest.fixture
def processos(monkeypatch):
    """Dicionário limpo de subprocessos + Popen falso (sem processo real)."""
    monkeypatch.setattr(servidor, "_PROCESSOS", {})
    monkeypatch.setattr(servidor.subprocess, "Popen", PopenFalso)
    PopenFalso.ultima = None
    return servidor._PROCESSOS


def test_processar_inicia_pipeline_em_segundo_plano(cliente, processos,
                                                    tmp_path, monkeypatch):
    # O subprocesso sai com `python main.py <video>` e a saída vai para o log.
    monkeypatch.setattr(PopenFalso, "wait", lambda self: None)
    resposta = cliente.post("/api/videos/teste.mp4/processar")
    assert resposta.status_code == 202
    corpo = resposta.json()
    assert corpo["processando"] is True
    assert corpo["etapa"] == main.ETAPAS[0]
    proc = PopenFalso.ultima
    assert proc.args[0] == sys.executable
    assert proc.args[1] == main.__file__
    assert proc.args[2].endswith("teste.mp4")
    # Ambiente com UTF-8 sem buffer (o log precisa aparecer em tempo real).
    assert proc.env["PYTHONIOENCODING"] == "utf-8"
    assert proc.env["PYTHONUNBUFFERED"] == "1"
    assert "teste.mp4" in processos


def test_processar_duplicado_devolve_409(cliente, processos):
    # Com poll() == None o processo conta como "rodando": segunda chamada
    # do mesmo vídeo devolve 409.
    resposta = cliente.post("/api/videos/teste.mp4/processar")
    assert resposta.status_code == 202
    segunda = cliente.post("/api/videos/teste.mp4/processar")
    assert segunda.status_code == 409
    assert "processado" in segunda.json()["detail"]


def test_processar_video_inexistente_devolve_404(cliente, processos):
    assert cliente.post("/api/videos/nao_existe.mp4/processar").status_code == 404


def test_escritas_devolvem_409_enquanto_processa(cliente, processos):
    # Enquanto o pipeline roda, a página só lê: qualquer escrita devolve 409
    # (o processo pode reescrever os mesmos arquivos).
    cliente.post("/api/videos/teste.mp4/processar")
    assert PopenFalso.ultima.poll() is None  # confirma: rodando
    assert cliente.patch("/api/videos/teste.mp4/cortes/1",
                         json={"nota": 9}).status_code == 409
    assert cliente.post("/api/videos/teste.mp4/cortes",
                        json={"inicio": 5.0, "fim": 15.0}).status_code == 409
    assert cliente.delete("/api/videos/teste.mp4/cortes/2").status_code == 409
    assert cliente.patch("/api/videos/teste.mp4/falas/0",
                         json={"texto": "oi"}).status_code == 409
    assert cliente.post("/api/videos/teste.mp4/gerar-textos?corte_id=1",
                        json={}).status_code == 409
    # Leituras continuam normais.
    assert cliente.get("/api/videos/teste.mp4/cortes").status_code == 200
    assert cliente.get("/api/videos/teste.mp4/processamento").status_code == 200


def test_processamento_reporta_estado_e_log(cliente, processos, tmp_path):
    # Processo já terminou com erro: código 1 e aviso com a linha FALHA.
    log = tmp_path / "saida" / "teste" / "processamento.log"
    log.write_text("linha normal\nFALHA: Ollama não respondeu em http://x\n",
                   encoding="utf-8")
    proc = PopenFalso(args=[], stdout=None, stderr=None, env=None)
    proc.codigo = 1
    processos["teste.mp4"] = proc
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo["processando"] is False
    assert corpo["codigo"] == 1
    assert "FALHA: Ollama não respondeu" in corpo["aviso"]
    assert corpo["linhas"] == ["linha normal",
                               "FALHA: Ollama não respondeu em http://x"]


def test_processamento_sem_historico(cliente, processos):
    # Nunca rodou: nada rodando, sem código, sem aviso e sem linhas de log.
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo == {"processando": False, "etapa": main.ETAPAS[0],
                     "codigo": None, "aviso": None, "linhas": []}


def test_processamento_sucesso_nao_tem_aviso(cliente, processos, tmp_path):
    # Terminou com código 0 mesmo com texto no log: nenhum aviso.
    (tmp_path / "saida" / "teste" / "processamento.log").write_text(
        "tudo certo\n", encoding="utf-8")
    proc = PopenFalso(args=[], stdout=None, stderr=None, env=None)
    proc.codigo = 0
    processos["teste.mp4"] = proc
    corpo = cliente.get("/api/videos/teste.mp4/processamento").json()
    assert corpo["codigo"] == 0
    assert corpo["aviso"] is None
    assert corpo["linhas"] == ["tudo certo"]


def test_pagina_tem_botao_e_painel_de_processamento(cliente):
    # Passo 73 é maior parte cliente: botão, painel, "Avançado" com <pre> e
    # as rotinas no app.js (só textContent, regra do projeto).
    pagina = cliente.get("/").text
    for id_ in ["btn-processar", "painel-processamento",
                "texto-processamento", "detalhes-processamento",
                "log-processamento"]:
        assert f'id="{id_}"' in pagina
    js = cliente.get("/web/app.js").text
    for nome in ["processarVideo", "atualizarProcessamento",
                 "atualizarBotaoProcessar", "agendarPollProcessamento"]:
        assert nome in js
    assert "innerHTML" not in js

# --- Passo 74: exportar aprovados ------------------------------------------


@pytest.fixture
def exportacoes(monkeypatch):
    """Dicionário de exportações limpo e `cortar_um`/`gerar_uma` falsos:
    nenhum FFmpeg é preciso nos testes do servidor."""
    monkeypatch.setattr(servidor, "_EXPORTACOES", {})

    def falso_cortar_um(video, pasta, corte):
        clipe = pasta / "clipes"
        clipe.mkdir(exist_ok=True)
        arquivo = clipe / f"corte_{corte['id']:03d}.mp4"
        arquivo.write_bytes(b"clipe falso")
        corte["arquivo"] = str(arquivo)
        return arquivo

    def falso_gerar_uma(arquivo, corte, transcricao, pasta, destino):
        destino.write_bytes(b"vertical falso")
        return destino

    monkeypatch.setattr(cortar, "cortar_um", falso_cortar_um)
    monkeypatch.setattr(legendas, "gerar_uma", falso_gerar_uma)
    return servidor._EXPORTACOES


def _esperar_exportacao(cliente, timeout=10.0):
    """Espera o thread de exportação terminar (poll no GET até rodando=False)
    e devolve o estado final."""
    limite = time.time() + timeout
    while time.time() < limite:
        corpo = cliente.get("/api/videos/teste.mp4/exportar").json()
        if not corpo["rodando"]:
            return corpo
        time.sleep(0.02)
    raise AssertionError("a exportação não terminou a tempo")


def _dois_aprovados(tmp_path):
    cortes = [dict(CORTES_FAKE[0], status="aprovado"), dict(CORTES_FAKE[1])]
    salvar_json(tmp_path / "saida" / "teste" / "cortes.json", cortes)
    return cortes


def test_exportar_aprovados_gera_prontos_com_txt(cliente, exportacoes,
                                                  tmp_path):
    # Só os aprovados são exportados: corte (cortar_um), vertical com legenda
    # (gerar_uma) e um .txt no formato de textos.salvar_txt, tudo em prontos/.
    _dois_aprovados(tmp_path)
    resposta = cliente.post("/api/videos/teste.mp4/exportar")
    assert resposta.status_code == 202
    assert resposta.json() == {"exportando": True}
    corpo = _esperar_exportacao(cliente)
    assert corpo["total"] == 2
    assert corpo["feitos"] == 2
    assert corpo["erros"] == []
    prontos = tmp_path / "saida" / "teste" / "prontos"
    for nome in ["corte_001.mp4", "corte_001.txt", "corte_002.mp4",
                 "corte_002.txt"]:
        assert (prontos / nome).exists(), f"faltou {nome}"
    # O .txt sai do corte aprovado: título, descrição e #tags.
    cortes = _cortes(tmp_path)
    cortes[1]["titulo"] = "Meu titulo"
    cortes[1]["descricao"] = "Minha descricao"
    cortes[1]["tags"] = ["risada", "podcast"]
    salvar_json(tmp_path / "saida" / "teste" / "cortes.json", cortes)
    cliente.post("/api/videos/teste.mp4/exportar")
    _esperar_exportacao(cliente)
    txt = (prontos / "corte_002.txt").read_text(encoding="utf-8")
    assert "Meu titulo" in txt
    assert "Minha descricao" in txt
    assert "#risada #podcast" in txt
    # `cortar_um` gravou `arquivo` nos cortes: cortes.json foi atualizado.
    cortes = _cortes(tmp_path)
    assert cortes[1]["arquivo"] is not None
    assert Path(cortes[1]["arquivo"]).exists()


def test_exportar_apaga_prontos_antigos(cliente, exportacoes, tmp_path):
    # Exportar de novo não pode deixar arquivo velho na pasta (o corte pode
    # ter sido reeditado ou descartado depois da exportação anterior).
    _dois_aprovados(tmp_path)
    prontos = tmp_path / "saida" / "teste" / "prontos"
    prontos.mkdir()
    velho = prontos / "corte_099.txt"
    velho.write_text("velho", encoding="utf-8")
    cliente.post("/api/videos/teste.mp4/exportar")
    _esperar_exportacao(cliente)
    assert not velho.exists()


def test_exportar_sem_aprovados_finaliza_vazio(cliente, exportacoes,
                                                tmp_path):
    # Sem aprovados: nada a exportar, mas a rota ainda funciona e termina.
    cortes = [dict(CORTES_FAKE[0]), dict(CORTES_FAKE[1], status="pendente",
                                        origem=None)]
    salvar_json(tmp_path / "saida" / "teste" / "cortes.json", cortes)
    cliente.post("/api/videos/teste.mp4/exportar")
    corpo = _esperar_exportacao(cliente)
    assert corpo == {"rodando": False, "total": 0, "feitos": 0, "erros": []}


def test_exportar_registra_erro_por_clipe_sem_parar(cliente, monkeypatch,
                                                    tmp_path):
    # Erro em um clipe (aqui, a legenda) vai para `erros` e os outros saem.
    _dois_aprovados(tmp_path)

    def gerar_com_falha(arquivo, corte, transcricao, pasta, destino):
        if corte["id"] == 1:
            raise RuntimeError("legenda quebrada")
        destino.write_bytes(b"vertical falso")
        return destino

    def falso_cortar_um(video, pasta, corte):
        clipe = pasta / "clipes"
        clipe.mkdir(exist_ok=True)
        arquivo = clipe / f"corte_{corte['id']:03d}.mp4"
        arquivo.write_bytes(b"clipe falso")
        corte["arquivo"] = str(arquivo)
        return arquivo

    monkeypatch.setattr(legendas, "gerar_uma", gerar_com_falha)
    monkeypatch.setattr(cortar, "cortar_um", falso_cortar_um)
    cliente.post("/api/videos/teste.mp4/exportar")
    corpo = _esperar_exportacao(cliente)
    assert corpo["total"] == 2
    assert corpo["feitos"] == 2
    assert len(corpo["erros"]) == 1
    assert "Corte 1" in corpo["erros"][0]
    assert "legenda quebrada" in corpo["erros"][0]
    prontos = tmp_path / "saida" / "teste" / "prontos"
    assert (prontos / "corte_002.mp4").exists()
    assert not (prontos / "corte_001.mp4").exists()


def test_exportar_duplicado_devolve_409(cliente, exportacoes):
    # Exportação em andamento: segunda chamada devolve 409 e a página só lê.
    exportacoes["teste.mp4"] = {"rodando": True, "total": 3, "feitos": 1,
                                "erros": []}
    resposta = cliente.post("/api/videos/teste.mp4/exportar")
    assert resposta.status_code == 409
    assert "exportado" in resposta.json()["detail"]
    assert cliente.patch("/api/videos/teste.mp4/cortes/1",
                         json={"nota": 9}).status_code == 409
    assert cliente.get("/api/videos/teste.mp4/exportar").json() == {
        "rodando": True, "total": 3, "feitos": 1, "erros": []}


def test_exportar_enquanto_processa_devolve_409(cliente, exportacoes,
                                                 processos):
    # Passo 73 + 74: com o pipeline rodando, exportar também devolve 409.
    cliente.post("/api/videos/teste.mp4/processar")
    assert cliente.post("/api/videos/teste.mp4/exportar").status_code == 409


def test_exportar_video_inexistente_devolve_404(cliente, exportacoes):
    assert cliente.post("/api/videos/nao_existe.mp4/exportar").status_code == 404
    assert cliente.get("/api/videos/nao_existe.mp4/exportar").status_code == 404


def test_exportar_status_sem_historico(cliente, exportacoes):
    corpo = cliente.get("/api/videos/teste.mp4/exportar").json()
    assert corpo == {"rodando": False, "total": 0, "feitos": 0, "erros": []}


def test_abrir_pasta_abre_o_explorador(cliente, exportacoes, processos,
                                       tmp_path):
    # "Abrir pasta" dispara explorer <saida>/<nome>/prontos (cria se faltar).
    assert not (tmp_path / "saida" / "teste" / "prontos").exists()
    resposta = cliente.post("/api/videos/teste.mp4/abrir-pasta")
    assert resposta.status_code == 200
    proc = PopenFalso.ultima
    assert proc.args[0] == "explorer"
    assert proc.args[1].endswith("prontos")
    assert (tmp_path / "saida" / "teste" / "prontos").is_dir()


def test_pagina_tem_botao_e_painel_de_exportacao(cliente):
    pagina = cliente.get("/").text
    for id_ in ["btn-exportar", "painel-exportacao", "texto-exportacao",
                "erros-exportacao", "btn-abrir-pasta"]:
        assert f'id="{id_}"' in pagina
    js = cliente.get("/web/app.js").text
    for nome in ["exportarVideo", "atualizarExportacao",
                  "atualizarBotaoExportar", "agendarPollExportacao",
                  "abrirPasta"]:
        assert nome in js
    assert "innerHTML" not in js
