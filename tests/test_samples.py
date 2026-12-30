"""Teste do Passo 65: pasta `samples/` — vídeos novos viram exemplos em
`dados/exemplos.json`; já gravados não são reprocessados; `montar_exemplos()`
traz até 8 de cada tipo (os mais novos, 3000 letras no total)."""

import json
from types import SimpleNamespace

import pytest

# Passo 41: no CI só existem pytest e numpy — sem ollama/pydantic o arquivo é
# pulado em vez de falhar.
pytest.importorskip("ollama")
pytest.importorskip("pydantic")

from clipador import samples as samples_mod
from clipador.samples import (
    _ler_exemplos,
    _videos_novos,
    ha_samples_novos,
    montar_exemplos,
    processar_sample,
    processar_samples,
)
from clipador.util import ler_json, salvar_json


class _FakeOllama:
    """Simula `ollama.chat` devolvendo uma resposta JSON com `porque`."""

    def __init__(self, porque: str):
        self.porque = porque
        self.chamadas = []

    def chat(self, **kwargs):
        self.chamadas.append(kwargs)
        conteudo = json.dumps({"porque": self.porque}, ensure_ascii=False)
        return SimpleNamespace(message=SimpleNamespace(content=conteudo))


def _fake_etapas(monkeypatch, falhas=()):
    """Substitui `audio`, `transcrever` e `eventos` por versões que escrevem
    arquivos falsos na pasta temporária. `falhas`: nomes de vídeos cujo áudio
    falha com SystemExit (vídeo sem áudio)."""

    def fake_audio(video, pasta):
        if video.name in falhas:
            raise SystemExit("vídeo sem áudio")
        salvar_json(pasta / "transcricao.json", {
            "duracao": 12.0,
            "segmentos": [
                {"inicio": 0.0, "fim": 4.0, "texto": "falha um"},
                {"inicio": 4.0, "fim": 8.0, "texto": "falha dois"},
            ],
        })

    def fake_transcrever(video, pasta):
        # `transcrever.executar` de verdade pula quando transcricao.json existe.
        pass

    def fake_eventos(video, pasta):
        salvar_json(pasta / "eventos.json",
                    [{"tipo": "risada", "inicio": 1.0, "fim": 2.5,
                      "confianca": 0.9}])

    monkeypatch.setattr(samples_mod.audio, "executar", fake_audio)
    monkeypatch.setattr(samples_mod.transcrever, "executar", fake_transcrever)
    monkeypatch.setattr(samples_mod.eventos, "executar", fake_eventos)


def test_ler_exemplos_sem_arquivo_devolve_lista_vazia(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert _ler_exemplos() == []


def test_ler_exemplos_corrompido_devolve_lista_vazia(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    samples_mod.ARQUIVO_EXEMPLOS.parent.mkdir(parents=True)
    samples_mod.ARQUIVO_EXEMPLOS.write_text("{ isso não é json", encoding="utf-8")
    assert _ler_exemplos() == []


def test_videos_novos_e_ha_samples_novos(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "samples" / "engracado").mkdir(parents=True)
    (tmp_path / "samples" / "interessante").mkdir(parents=True)
    (tmp_path / "samples" / "engracado" / "a.mp4").write_bytes(b"x")
    (tmp_path / "samples" / "interessante" / "b.mkv").write_bytes(b"y")
    (tmp_path / "samples" / "engracado" / "nota.txt").write_text("oi")

    assert ha_samples_novos() is True
    novos = {p.name for p, _ in _videos_novos()}
    assert novos == {"a.mp4", "b.mkv"}  # .txt não é vídeo

    # Passo 65 item 4: gravado não é processado de novo — mesmo sem o vídeo.
    samples_mod.ARQUIVO_EXEMPLOS.parent.mkdir(parents=True, exist_ok=True)
    salvar_json(samples_mod.ARQUIVO_EXEMPLOS,
                [{"nome": "a.mp4", "tipo": "engracado"}])
    assert [p.name for p, _ in _videos_novos()] == ["b.mkv"]
    (tmp_path / "samples" / "interessante" / "b.mkv").unlink()
    assert ha_samples_novos() is False


def test_processar_sample_grava_registro_e_apaga_pasta(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pasta_samples = tmp_path / "samples" / "engracado"
    pasta_samples.mkdir(parents=True)
    video = pasta_samples / "piada.mp4"
    video.write_bytes(b"0123456789")
    _fake_etapas(monkeypatch)
    monkeypatch.setattr(samples_mod, "ollama", _FakeOllama("porque funciona"))

    registro = processar_sample(video, "engracado")

    assert registro == {
        "nome": "piada.mp4",
        "tamanho": 10,
        "tipo": "engracado",
        "falas": "falha um falha dois",
        "eventos": [{"tipo": "risada", "inicio": 1.0, "fim": 2.5,
                     "confianca": 0.9}],
        "porque": "porque funciona",
    }
    # Passo 65 item 3: pasta temporária apagada no fim.
    assert not (tmp_path / "saida" / "_samples" / "piada").exists()


def test_processar_sample_corta_falas_e_porque(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pasta_samples = tmp_path / "samples" / "interessante"
    pasta_samples.mkdir(parents=True)
    video = pasta_samples / "longo.mp4"
    video.write_bytes(b"x")

    def fake_audio_com_falas_longas(v, pasta):
        salvar_json(pasta / "transcricao.json", {
            "duracao": 5.0,
            "segmentos": [{"inicio": 0.0, "fim": 5.0, "texto": "a" * 900}],
        })

    monkeypatch.setattr(samples_mod.audio, "executar", fake_audio_com_falas_longas)
    monkeypatch.setattr(samples_mod.transcrever, "executar", lambda v, p: None)
    monkeypatch.setattr(samples_mod.eventos, "executar", lambda v, p: None)
    monkeypatch.setattr(samples_mod, "ollama",
                        _FakeOllama(" ".join(f"p{i}" for i in range(30))))

    registro = processar_sample(video, "interessante")

    # Passo 65: falas até 400 letras e porque até 20 palavras.
    assert registro["falas"] == "a" * samples_mod.MAX_FALAS
    assert len(registro["porque"].split()) == samples_mod.MAX_PALAVRAS_PORQUE
    assert registro["porque"] == " ".join(f"p{i}" for i in range(20))


def test_processar_samples_pula_ja_gravados_e_erros_nao_parem_o_lote(
        tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "samples" / "engracado").mkdir(parents=True)
    bom = tmp_path / "samples" / "engracado" / "bom.mp4"
    ruim = tmp_path / "samples" / "engracado" / "ruim.mp4"
    bom.write_bytes(b"x")
    ruim.write_bytes(b"y")
    _fake_etapas(monkeypatch, falhas=("ruim.mp4",))
    fake = _FakeOllama("porque")
    monkeypatch.setattr(samples_mod, "ollama", fake)

    assert processar_samples() == 1  # só o bom; ruim falha com SystemExit
    exemplos = ler_json(samples_mod.ARQUIVO_EXEMPLOS)
    assert [e["nome"] for e in exemplos] == ["bom.mp4"]

    # Rodar de novo: nada novo, nada reprocessado (IA só foi chamada uma vez,
    # para o sample que funcionou; o que falhou será tentado de novo).
    assert processar_samples() == 0
    assert len(fake.chamadas) == 1


def test_montar_exemplos_vazio_devolve_string_vazia(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert montar_exemplos() == ""


def test_montar_exemplos_ate_oito_por_tipo_os_mais_novos(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    exemplos = []
    for i in range(10):
        exemplos.append({"nome": f"e{i}.mp4", "tipo": "engracado",
                         "porque": f"porque {i}", "falas": f"falas {i}"})
    for i in range(3):
        exemplos.append({"nome": f"i{i}.mp4", "tipo": "interessante",
                         "porque": f"porque i{i}", "falas": f"falas i{i}"})
    samples_mod.ARQUIVO_EXEMPLOS.parent.mkdir(parents=True, exist_ok=True)
    salvar_json(samples_mod.ARQUIVO_EXEMPLOS, exemplos)

    texto = montar_exemplos()

    # Até 8 de cada tipo, os mais novos (os últimos da lista).
    assert "porque 9" in texto
    assert "porque 2" in texto
    assert "porque 1 " not in texto  # os dois mais antigos de fora
    assert "porque 0 " not in texto
    assert "porque i0" in texto and "porque i2" in texto
    assert "Exemplos de trechos engracado" in texto
    assert "Exemplos de trechos interessante" in texto


def test_montar_exemplos_inclui_motivo_escrito_pelo_usuario(tmp_path, monkeypatch):
    # Passo 77: um sample com `motivo_usuario` mostra o motivo do usuário.
    monkeypatch.chdir(tmp_path)
    exemplos = [
        {"nome": "e0.mp4", "tipo": "engracado", "porque": "porque 0",
         "falas": "falas 0", "motivo_usuario": "ri do jeito dele"},
        {"nome": "e1.mp4", "tipo": "engracado", "porque": "porque 1",
         "falas": "falas 1"},
    ]
    samples_mod.ARQUIVO_EXEMPLOS.parent.mkdir(parents=True, exist_ok=True)
    salvar_json(samples_mod.ARQUIVO_EXEMPLOS, exemplos)

    texto = montar_exemplos()

    assert "Motivo do usuário: ri do jeito dele" in texto
    # Quem não tem motivo escrito continua com a linha de sempre.
    linhas = texto.splitlines()
    linha_sem_motivo = [ln for ln in linhas if "porque 1" in ln][0]
    assert "Motivo do usuário" not in linha_sem_motivo


def test_montar_exemplos_respeita_o_teto_de_letras(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    exemplos = [{"nome": f"e{i}.mp4", "tipo": "engracado",
                 "porque": f"porque {i}", "falas": "f" * 200}
                for i in range(8)]
    samples_mod.ARQUIVO_EXEMPLOS.parent.mkdir(parents=True, exist_ok=True)
    salvar_json(samples_mod.ARQUIVO_EXEMPLOS, exemplos)

    texto = montar_exemplos(max_chars=100)
    assert len(texto) <= 100