"""Teste do Passo 28: dois vídeos com o mesmo nome geram duas saídas;
saída antiga sem origem.json é adotada; mesma origem reutiliza a pasta."""

from clipador.util import ler_json, pasta_do_video


def _video(tmp_path, sub, conteudo: bytes):
    pasta = tmp_path / sub
    pasta.mkdir(parents=True)
    video = pasta / "teste.mp4"
    video.write_bytes(conteudo)
    return video


def test_dois_testes_de_pastas_diferentes_geram_duas_saidas(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video_a = _video(tmp_path, "a", b"conteudo-do-video-A")
    video_b = _video(tmp_path, "b", b"conteudo-B-muito-maior-para-diferenciar")

    pasta_a = pasta_do_video(video_a)
    pasta_b = pasta_do_video(video_b)

    assert pasta_a != pasta_b
    assert pasta_a.name == "teste"
    assert pasta_b.name == "teste_2"
    # Cada pasta tem origem.json apontando para o vídeo certo.
    origem_a = ler_json(pasta_a / "origem.json")
    origem_b = ler_json(pasta_b / "origem.json")
    assert origem_a["caminho"] == str(video_a.resolve())
    assert origem_b["caminho"] == str(video_b.resolve())
    assert origem_a["tamanho"] == video_a.stat().st_size
    assert origem_b["modificado"] == video_b.stat().st_mtime


def test_mesmo_video_reutiliza_a_mesma_pasta(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video = _video(tmp_path, "a", b"conteudo-123")

    primeira = pasta_do_video(video)
    segunda = pasta_do_video(video)
    terceira = pasta_do_video(video)

    assert primeira == segunda == terceira
    # Nenhuma pasta _2 foi criada.
    assert not (tmp_path / "saida" / "teste_2").exists()


def test_saida_antiga_sem_origem_e_adotada(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video = _video(tmp_path, "a", b"novo-conteudo")
    # Saída antiga: pasta com cortes.json e sem origem.json.
    pasta_antiga = tmp_path / "saida" / "teste"
    pasta_antiga.mkdir(parents=True)
    (pasta_antiga / "cortes.json").write_text("[]", encoding="utf-8")

    pasta = pasta_do_video(video)

    assert pasta.resolve() == pasta_antiga.resolve()
    origem = ler_json(pasta / "origem.json")
    assert origem["caminho"] == str(video.resolve())
    # O conteúdo antigo continua lá.
    assert (pasta / "cortes.json").exists()


def test_terceiro_video_com_o_mesmo_nome_gera_terceira_pasta(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video_a = _video(tmp_path, "a", b"primeiro")
    video_b = _video(tmp_path, "b", b"segundo-diferente")
    video_c = _video(tmp_path, "c", b"terceiro-diferente")

    pasta_a = pasta_do_video(video_a)
    pasta_b = pasta_do_video(video_b)
    pasta_c = pasta_do_video(video_c)

    assert [p.name for p in (pasta_a, pasta_b, pasta_c)] == ["teste", "teste_2", "teste_3"]
    # Voltar ao primeiro vídeo reutiliza a pasta original.
    assert pasta_do_video(video_a) == pasta_a
    assert pasta_do_video(video_b) == pasta_b
