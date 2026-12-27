"""Teste do Passo 40: `saida/resumo.txt` no fim do lote (tempo por etapa,
total de cortes e erros) e a opção `--limpar`, que apaga só `audio.wav`,
`quadros/` e `unificados/`."""

import subprocess

import pytest

import main
from clipador.util import ler_json, salvar_json


def _pasta_com_pesados(tmp_path, nome="a"):
    """Cria `saida/<nome>/` com pesados e arquivos que NÃO podem ser apagados."""
    pasta = tmp_path / "saida" / nome
    pasta.mkdir(parents=True)
    (pasta / "audio.wav").write_bytes(b"RIFFxxxx")
    (pasta / "quadros").mkdir()
    (pasta / "quadros" / "q_001_00.png").write_bytes(b"PNG")
    (pasta / "unificados").mkdir()
    (pasta / "unificados" / "parte_001.mp4").write_bytes(b"MP4")
    (pasta / "unificados" / "lista.txt").write_text("file 'x'", encoding="utf-8")
    # O que NÃO pode sumir:
    salvar_json(pasta / "cortes.json", [{"id": 1}])
    salvar_json(pasta / "transcricao.json", [{"inicio": 0.0}])
    (pasta / "concluido.txt").write_text("ok", encoding="utf-8")
    return pasta


# --- _contar_cortes -----------------------------------------------------------

def test_contar_cortes_sem_arquivo(tmp_path):
    assert main._contar_cortes(tmp_path) == 0


def test_contar_cortes_json_corrompido(tmp_path):
    (tmp_path / "cortes.json").write_text("{inválido", encoding="utf-8")
    assert main._contar_cortes(tmp_path) == 0


def test_contar_cortes_json_que_nao_e_lista(tmp_path):
    salvar_json(tmp_path / "cortes.json", {"cortes": []})
    assert main._contar_cortes(tmp_path) == 0


def test_contar_cortes_lista(tmp_path):
    salvar_json(tmp_path / "cortes.json", [{"id": 1}, {"id": 2}, {"id": 3}])
    assert main._contar_cortes(tmp_path) == 3


# --- _limpar_pesados ----------------------------------------------------------

def test_limpar_apaga_so_os_pesados(tmp_path):
    pasta = _pasta_com_pesados(tmp_path)

    apagados = main._limpar_pesados(pasta)

    assert not (pasta / "audio.wav").exists()
    assert not (pasta / "quadros").exists()
    assert not (pasta / "unificados").exists()
    # JSONs, clipes e marcações ficam intactos.
    assert ler_json(pasta / "cortes.json") == [{"id": 1}]
    assert ler_json(pasta / "transcricao.json") == [{"inicio": 0.0}]
    assert (pasta / "concluido.txt").exists()
    assert {p.name for p in apagados} == {"audio.wav", "quadros", "unificados"}


def test_limpar_sem_nada_para_apagar(tmp_path):
    assert main._limpar_pesados(tmp_path) == []


# --- _escrever_resumo ---------------------------------------------------------

def _registro(nome, status, tempos=None, cortes=0, erro=None):
    return {"nome": nome, "status": status, "tempos": tempos or {},
            "cortes": cortes, "erro": erro}


def test_resumo_com_tudo_ok(tmp_path):
    caminho = tmp_path / "resumo.txt"
    registros = [
        _registro("a.mp4", "concluido",
                  tempos={"audio": 1.5, "transcrever": 2.0, "cortar": 0.5},
                  cortes=2),
        _registro("b.mp4", "pulado", cortes=1),
    ]

    main._escrever_resumo(caminho, registros)

    texto = caminho.read_text(encoding="utf-8")
    assert "Resumo do lote" in texto
    assert "Videos: 2 | concluidos: 1 | pulados: 1 | com erro: 0" in texto
    # Tempo por etapa (soma de todos os vídeos).
    assert "audio: 1.5s" in texto
    assert "transcrever: 2.0s" in texto
    assert "cortar: 0.5s" in texto
    # Total de cortes.
    assert "Total de cortes: 3" in texto
    # Sem erros.
    assert "(nenhum)" in texto


def test_resumo_com_erro(tmp_path):
    caminho = tmp_path / "resumo.txt"
    registros = [
        _registro("a.mp4", "concluido", tempos={"audio": 1.0}, cortes=1),
        _registro("c.mp4", "erro", tempos={"audio": 2.0, "eventos": 0.5},
                  cortes=0, erro="etapa notas: Command failed"),
    ]

    main._escrever_resumo(caminho, registros)

    texto = caminho.read_text(encoding="utf-8")
    assert "com erro: 1" in texto
    assert "c.mp4: etapa notas: Command failed" in texto
    # O tempo parcial da etapa que falhou entra na soma.
    assert "audio: 3.0s" in texto
    assert "eventos: 0.5s" in texto


def test_resumo_sem_etapa_nenhuma(tmp_path):
    caminho = tmp_path / "resumo.txt"
    main._escrever_resumo(caminho, [_registro("a.mp4", "pulado")])
    texto = caminho.read_text(encoding="utf-8")
    assert "(nenhuma etapa rodou)" in texto
    assert "Total de cortes: 0" in texto


# --- processar_video devolve estatísticas ------------------------------------

def test_processar_video_devolve_tempos_e_cortes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video = tmp_path / "videos" / "a.mp4"
    video.parent.mkdir()
    video.write_bytes(b"fake")
    rodadas = []
    monkeypatch.setattr(main, "_rodar_etapa",
                        lambda etapa, v: rodadas.append(etapa))
    # Cortes que já existem na pasta contam para o resumo (campos mínimos para
    # a herança do Passo 26 não reclamar).
    pasta = tmp_path / "saida" / "a"
    pasta.mkdir(parents=True)
    salvar_json(pasta / "cortes.json", [
        {"id": 1, "inicio": 0.0, "fim": 10.0, "status": "pendente"},
        {"id": 2, "inicio": 20.0, "fim": 30.0, "status": "pendente"},
    ])

    estatisticas = main.processar_video(video)

    assert rodadas == main.ETAPAS
    assert estatisticas["cortes"] == 2
    assert set(estatisticas["tempos"]) == set(main.ETAPAS)
    assert (pasta / "concluido.txt").exists()


def test_processar_video_em_erro_leva_estatisticas_parciais(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video = tmp_path / "videos" / "a.mp4"
    video.parent.mkdir()
    video.write_bytes(b"fake")

    def falso_rodar(etapa, v):
        if etapa == "eventos":
            raise subprocess.CalledProcessError(1, "cmd")

    monkeypatch.setattr(main, "_rodar_etapa", falso_rodar)

    with pytest.raises(subprocess.CalledProcessError) as presa:
        main.processar_video(video)

    # As estatísticas parciais (até a etapa que falhou) viajam com o erro.
    assert set(presa.value.tempos_parciais) == {"audio", "transcrever"}
    assert not (tmp_path / "saida" / "a" / "concluido.txt").exists()


def test_rodar_etapa_anexa_a_etapa_ao_erro(tmp_path, monkeypatch):
    # Com um vídeo inexistente, `clipador.audio` sai com erro 1 e o
    # `_rodar_etapa` precisa anexar `erro.etapa` para o resumo do lote.
    monkeypatch.chdir(tmp_path)
    with pytest.raises(subprocess.CalledProcessError) as presa:
        main._rodar_etapa("audio", tmp_path / "nao_existe.mp4")
    assert presa.value.etapa == "audio"


# --- CLI: --limpar ------------------------------------------------------------

def test_cli_limpar_em_pasta(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    video = tmp_path / "videos" / "a.mp4"
    video.parent.mkdir()
    video.write_bytes(b"fake")
    pasta = _pasta_com_pesados(tmp_path)

    monkeypatch.setattr(main.sys, "argv", ["main.py", "videos", "--limpar"])
    main.main()

    assert not (pasta / "audio.wav").exists()
    assert not (pasta / "quadros").exists()
    assert not (pasta / "unificados").exists()
    # O resto fica: --limpar não processa nem apaga JSONs.
    assert ler_json(pasta / "cortes.json") == [{"id": 1}]
    assert (pasta / "concluido.txt").exists()
    # E não grava resumo (só processamento de lote grava).
    assert not (tmp_path / "saida" / "resumo.txt").exists()


def test_cli_limpar_em_video_unico(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    video = tmp_path / "videos" / "a.mp4"
    video.parent.mkdir()
    video.write_bytes(b"fake")
    pasta = _pasta_com_pesados(tmp_path)

    monkeypatch.setattr(main.sys, "argv",
                        ["main.py", str(video), "--limpar"])
    main.main()

    assert not (pasta / "audio.wav").exists()
    assert not (pasta / "quadros").exists()
    assert not (pasta / "unificados").exists()
    assert ler_json(pasta / "cortes.json") == [{"id": 1}]


def test_cli_limpar_pasta_sem_videos(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    vazio = tmp_path / "videos"
    vazio.mkdir()

    monkeypatch.setattr(main.sys, "argv", ["main.py", "videos", "--limpar"])
    with pytest.raises(SystemExit) as presa:
        main.main()
    assert presa.value.code == 1