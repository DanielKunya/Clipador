"""Passos 9 e 54: geração de textos e o arquivo corte_XXX.txt.

Só funções puras — nenhuma chamada real ao Ollama (os testes de
`gerar_para_corte` param antes da rede: corte sem falas levanta ValueError)."""

import pytest

pytest.importorskip("ollama")
pytest.importorskip("pydantic")

from clipador.textos import gerar_para_corte, salvar_txt  # noqa: E402


def test_salvar_txt_escreve_titulo_descricao_e_tags(tmp_path):
    corte = {"id": 7, "titulo": "Meu título", "descricao": "Minha descrição.",
             "tags": ["engraçado", "video"]}
    caminho = salvar_txt(corte, tmp_path)
    assert caminho == tmp_path / "clipes" / "corte_007.txt"
    texto = caminho.read_text(encoding="utf-8")
    assert "Meu título" in texto
    assert "Minha descrição." in texto
    assert "#engraçado" in texto
    assert "#video" in texto


def test_salvar_txt_aceita_tags_como_texto_separado(tmp_path):
    corte = {"id": 1, "titulo": "T", "descricao": "D", "tags": "a, b"}
    texto = salvar_txt(corte, tmp_path).read_text(encoding="utf-8")
    assert "#a" in texto
    assert "#b" in texto


def test_salvar_txt_sem_tags_gera_so_titulo_e_descricao(tmp_path):
    corte = {"id": 2, "titulo": "Só título", "descricao": None, "tags": None}
    caminho = salvar_txt(corte, tmp_path)
    texto = caminho.read_text(encoding="utf-8")
    assert "Só título" in texto
    assert "#" not in texto


def test_gerar_para_corte_sem_falas_levanta_value_error():
    # Sem chamada ao Ollama: o erro acontece antes, por não haver falas.
    corte = {"id": 1, "inicio": 0.0, "fim": 5.0}
    transcricao = {"segmentos": []}
    with pytest.raises(ValueError):
        gerar_para_corte(corte, transcricao)


def test_gerar_para_corte_falas_fora_do_trecho_levanta_value_error():
    corte = {"id": 1, "inicio": 10.0, "fim": 15.0}
    transcricao = {"segmentos": [{"inicio": 0.0, "fim": 2.0, "texto": "oi"}]}
    with pytest.raises(ValueError):
        gerar_para_corte(corte, transcricao)


def test_executar_pula_cortes_com_textos_editados(tmp_path, monkeypatch):
    # Passo 54, item 4: corte com `textos_editados` não é sobrescrevido pela
    # IA; descartado também não. Nenhum dos dois chama a geração.
    from clipador import textos
    from clipador.util import salvar_json

    cortes = [
        {"id": 1, "status": "aprovado", "inicio": 0.0, "fim": 5.0,
         "textos_editados": True, "titulo": "meu", "descricao": "minha",
         "tags": ["minha"]},
        {"id": 2, "status": "descartado", "inicio": 0.0, "fim": 5.0},
    ]
    pasta = tmp_path / "saida" / "video"
    pasta.mkdir(parents=True)
    salvar_json(pasta / "cortes.json", cortes)
    salvar_json(pasta / "transcricao.json", {"segmentos": []})

    def nunca(*args, **kwargs):
        pytest.fail("gerar_para_corte não deveria ser chamado")

    monkeypatch.setattr(textos, "gerar_para_corte", nunca)
    monkeypatch.setattr(textos.ollama, "generate", lambda **kwargs: None)
    textos.executar(tmp_path / "video.mp4", pasta)

    # O texto editado continua intacto.
    assert cortes[0]["titulo"] == "meu"
    assert cortes[0]["descricao"] == "minha"


def test_executar_apaga_txt_antigos_e_regrava_editados(tmp_path, monkeypatch):
    # Passo 60: no começo apaga os corte_*.txt antigos; no fim grava o .txt
    # para todo corte não descartado que tenha título, inclusive o editado.
    from clipador import textos
    from clipador.util import salvar_json

    cortes = [
        {"id": 5, "status": "aprovado", "inicio": 0.0, "fim": 5.0,
         "textos_editados": True, "titulo": "meu título", "descricao": "d"},
        {"id": 6, "status": "descartado", "inicio": 0.0, "fim": 5.0,
         "titulo": "não_gravar"},
        {"id": 7, "status": "aprovado", "inicio": 0.0, "fim": 5.0},
    ]
    pasta = tmp_path / "saida" / "video"
    clipes = pasta / "clipes"
    clipes.mkdir(parents=True)
    salvar_json(pasta / "cortes.json", cortes)
    salvar_json(pasta / "transcricao.json", {"segmentos": []})
    # Txt antigo de execução anterior (id que não bate mais com nada).
    (clipes / "corte_009.txt").write_text("descrição velha", encoding="utf-8")

    def sem_falas(*args, **kwargs):
        # O corte 7 (sem `textos_editados`) passa pela geração; sem falas a IA
        # é pulada e o corte fica sem título.
        raise ValueError("sem falas")

    monkeypatch.setattr(textos, "gerar_para_corte", sem_falas)
    monkeypatch.setattr(textos.ollama, "generate", lambda **kwargs: None)
    textos.executar(tmp_path / "video.mp4", pasta)

    # O txt antigo foi apagado e não voltou.
    assert not (clipes / "corte_009.txt").exists()
    # O corte editado (com título) ganhou o .txt dele.
    gravado = (clipes / "corte_005.txt").read_text(encoding="utf-8")
    assert "meu título" in gravado
    # Descartado e corte sem título não ganharam .txt.
    assert not (clipes / "corte_006.txt").exists()
    assert not (clipes / "corte_007.txt").exists()