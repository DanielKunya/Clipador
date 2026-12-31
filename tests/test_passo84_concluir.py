"""Passo 84: botão "Concluir" — exportar aprovados e juntar os verticais
em `prontos/compilado.mp4`.

Duas camadas:
- `compilar.juntar_verticais` isolado, com um `subprocess.run` falso que
  cria arquivos não vazios no destino (PCM na unificação, AAC na junção,
  padrão .tmp → replace do Passo 27);
- a fiação no servidor: compilado sai junto com os clipes, erro do
  compilado vai para `erros` sem parar os outros e, sem vertical pronto,
  a compilação é pulada."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from clipador import compilar, cortar, legendas, servidor  # noqa: E402
from clipador.util import salvar_json  # noqa: E402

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


# --- juntar_verticais isolado ------------------------------------------------


class RunFalso:
    """Substitui `subprocess.run`: grava no último argumento (o destino) e
    guarda todas as chamadas para inspeção. `vazio=True` simula um FFmpeg
    que terminou sem erro mas deixou o arquivo com 0 bytes."""

    def __init__(self, vazio=False):
        self.chamadas = []
        self.vazio = vazio

    def __call__(self, args, check=False, **kwargs):
        self.chamadas.append(list(args))
        Path(args[-1]).write_bytes(b"" if self.vazio else b"ffmpeg falso")
        return subprocess.CompletedProcess(args, 0)


def _pasta_com_partes(tmp_path, nomes=("corte_001.mp4", "corte_002.mp4")):
    prontos = tmp_path / "prontos"
    prontos.mkdir()
    for nome in nomes:
        (prontos / nome).write_bytes(b"vertical falso")
    return prontos


def test_juntar_sem_partes_levanta_value_error(tmp_path, monkeypatch):
    run = RunFalso()
    monkeypatch.setattr(subprocess, "run", run)
    prontos = _pasta_com_partes(tmp_path, nomes=())
    with pytest.raises(ValueError, match="nenhum clipe pronto"):
        compilar.juntar_verticais(prontos)
    assert run.chamadas == []


def test_juntar_ignora_tmp_sobrado(tmp_path, monkeypatch):
    # `corte_001.tmp.mp4` casa o glob, mas não é parte: o sufixo não é
    # número. Sobrou de exportação anterior — não pode entrar no compilado.
    run = RunFalso()
    monkeypatch.setattr(subprocess, "run", run)
    prontos = _pasta_com_partes(tmp_path)
    (prontos / "corte_001.tmp.mp4").write_bytes(b"sobrou")
    compilar.juntar_verticais(prontos)
    # Uma unificação por parte real (2) + uma junção = 3 chamadas.
    assert len(run.chamadas) == 3


def test_juntar_unifica_cadaparte_em_pcm_e_junta_com_aac(tmp_path,
                                                         monkeypatch):
    run = RunFalso()
    monkeypatch.setattr(subprocess, "run", run)
    prontos = _pasta_com_partes(tmp_path)
    compilado = compilar.juntar_verticais(prontos)

    assert compilado == prontos / "compilado.mp4"
    assert compilado.exists()
    # 2 unificações (PCM) + 1 junção (AAC).
    assert len(run.chamadas) == 3
    unificacao, juncao = run.chamadas[0], run.chamadas[-1]
    # Passo 47: cada parte vira .mkv com PCM 48 kHz estéreo, vídeo copiado.
    assert "-c:v" in unificacao and "copy" in unificacao
    assert "-c:a" in unificacao and "pcm_s16le" in unificacao
    assert "48000" in unificacao and "-ac" in unificacao
    assert unificacao[-1].endswith(".tmp.mkv")
    # Junção: concat com vídeo copiado e áudio AAC uma única vez.
    assert "-f" in juncao and "concat" in juncao
    assert "-safe" in juncao and "0" in juncao
    assert "-c:a" in juncao and "aac" in juncao
    assert "-b:a" in juncao and "192k" in juncao
    assert juncao[-1].endswith("compilado.tmp.mp4")
    # Passo 27: nada de .tmp sobrando depois do replace.
    assert not list(prontos.glob("*.tmp.*"))
    assert list((prontos / "unificados").glob("parte_*.mkv"))


def test_juntar_ffmpeg_com_falha_propaga(tmp_path, monkeypatch):
    def run_com_falha(args, check=False, **kwargs):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(subprocess, "run", run_com_falha)
    prontos = _pasta_com_partes(tmp_path)
    with pytest.raises(subprocess.CalledProcessError):
        compilar.juntar_verticais(prontos)
    assert not (prontos / "compilado.mp4").exists()


def test_juntar_arquivo_vazio_levanta_runtime_error(tmp_path, monkeypatch):
    run = RunFalso(vazio=True)
    monkeypatch.setattr(subprocess, "run", run)
    prontos = _pasta_com_partes(tmp_path)
    with pytest.raises(RuntimeError, match="vazio"):
        compilar.juntar_verticais(prontos)
    assert not (prontos / "compilado.mp4").exists()


# --- fiação no servidor ------------------------------------------------------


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


@pytest.fixture
def exportacoes(monkeypatch):
    """Exportações limpa + cortes/legendas falsos (os verticais `gerar_uma`
    viram arquivos reais para o glob do compilado não ficar vazio)."""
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
    limite = time.time() + timeout
    while time.time() < limite:
        corpo = cliente.get("/api/videos/teste.mp4/exportar").json()
        if not corpo["rodando"]:
            return corpo
        time.sleep(0.02)
    raise AssertionError("a exportação não terminou a tempo")


def _dois_aprovados(tmp_path):
    cortes = [dict(corte, status="aprovado") for corte in CORTES_FAKE]
    salvar_json(tmp_path / "saida" / "teste" / "cortes.json", cortes)


def test_exportar_gera_compilado_junto_com_os_clipes(cliente, exportacoes,
                                                     tmp_path, monkeypatch):
    # Passo 84: com o `juntar_verticais` de verdade (FFmpeg falso), o
    # exportar termina com compilado.mp4 na pasta prontos e sem erros.
    _dois_aprovados(tmp_path)
    run = RunFalso()
    monkeypatch.setattr(subprocess, "run", run)
    cliente.post("/api/videos/teste.mp4/exportar")
    corpo = _esperar_exportacao(cliente)
    assert corpo == {"rodando": False, "total": 2, "feitos": 2, "erros": []}
    prontos = tmp_path / "saida" / "teste" / "prontos"
    assert (prontos / "compilado.mp4").exists()
    assert (prontos / "corte_001.mp4").exists()
    assert (prontos / "corte_002.mp4").exists()
    # 2 unificações + 1 junção — o compilado usou os verticais prontos.
    assert len(run.chamadas) == 3


def test_exportar_erro_do_compilado_nao_para_os_clipes(cliente, exportacoes,
                                                       tmp_path, monkeypatch):
    # Compilado quebrado: o erro vai para `erros` e os clipes continuam.
    _dois_aprovados(tmp_path)

    def juntar_com_falha(prontos):
        raise RuntimeError("boom")

    monkeypatch.setattr(compilar, "juntar_verticais", juntar_com_falha)
    cliente.post("/api/videos/teste.mp4/exportar")
    corpo = _esperar_exportacao(cliente)
    assert corpo["total"] == 2
    assert corpo["feitos"] == 2
    assert len(corpo["erros"]) == 1
    assert corpo["erros"][0].startswith("Compilado: ")
    assert "boom" in corpo["erros"][0]
    prontos = tmp_path / "saida" / "teste" / "prontos"
    assert (prontos / "corte_001.mp4").exists()
    assert (prontos / "corte_002.mp4").exists()


def test_exportar_sem_verticais_pula_o_compilado(cliente, exportacoes,
                                                 tmp_path, monkeypatch):
    # Sem nenhum vertical pronto (ninguém aprovado): a compilação nem roda.
    cortes = [dict(corte, status="pendente") for corte in CORTES_FAKE]
    salvar_json(tmp_path / "saida" / "teste" / "cortes.json", cortes)

    def juntar_nunca(prontos):
        raise AssertionError("juntar_verticais não deveria rodar")

    monkeypatch.setattr(compilar, "juntar_verticais", juntar_nunca)
    cliente.post("/api/videos/teste.mp4/exportar")
    corpo = _esperar_exportacao(cliente)
    assert corpo == {"rodando": False, "total": 0, "feitos": 0, "erros": []}
    prontos = tmp_path / "saida" / "teste" / "prontos"
    assert not (prontos / "compilado.mp4").exists()