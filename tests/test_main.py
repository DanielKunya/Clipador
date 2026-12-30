"""Passo 48: conferir o Ollama antes de começar — sem processar nada se ele
estiver fechado ou sem o modelo."""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import diagnostico  # noqa: E402
import main  # noqa: E402
from clipador.util import salvar_json  # noqa: E402


def _marcar_tudo_concluido(pasta: Path) -> None:
    salvar_json(pasta / "progresso.json",
                {etapa: "concluido" for etapa in main.ETAPAS})


def test_precisa_ollama_quando_falta_etapa_de_ia(tmp_path):
    # Só audio/transcrever/eventos concluídos — notas ainda falta.
    salvar_json(tmp_path / "progresso.json",
                {"audio": "concluido", "transcrever": "concluido",
                 "eventos": "concluido"})
    assert main._precisa_ollama(tmp_path, None) is True


def test_precisa_ollama_falso_quando_tudo_concluido(tmp_path):
    _marcar_tudo_concluido(tmp_path)
    assert main._precisa_ollama(tmp_path, None) is False
    # `--refazer miniatura` não refaz nenhuma etapa de IA.
    assert main._precisa_ollama(tmp_path, "miniatura") is False


def test_precisa_ollama_com_refazer_que_refaz_ia(tmp_path):
    _marcar_tudo_concluido(tmp_path)
    # Refazer `notas` exige Ollama.
    assert main._precisa_ollama(tmp_path, "notas") is True
    # Refazer uma etapa antes de `textos` refaz todas as seguintes, inclusive
    # as de IA (`notas`, `reavaliar`, `textos`).
    assert main._precisa_ollama(tmp_path, "cortar") is True


def test_checar_ollama_fora_sai_com_codigo_1(monkeypatch, capsys):
    # Passo 48: Ollama fechado -> "Abra o Ollama e tente de novo", código 1.
    monkeypatch.setattr(diagnostico, "checar_ollama",
                        lambda: (diagnostico.FALHA, "Ollama não respondeu"))
    with pytest.raises(SystemExit) as saida:
        main._checar_ollama_ou_saia()
    assert saida.value.code == 1
    assert "Abra o Ollama e tente de novo." in capsys.readouterr().out


def test_checar_modelo_ausente_sai_com_codigo_1(monkeypatch, capsys):
    monkeypatch.setattr(diagnostico, "checar_ollama",
                        lambda: (diagnostico.OK, "Ollama rodando"))
    monkeypatch.setattr(
        diagnostico, "checar_modelo",
        lambda: (diagnostico.FALHA,
                 "modelo qwen3:8b não encontrado "
                 "(rode: ollama pull qwen3:8b)"))
    with pytest.raises(SystemExit) as saida:
        main._checar_ollama_ou_saia()
    assert saida.value.code == 1
    assert "ollama pull qwen3:8b" in capsys.readouterr().out


def test_tudo_ok_nao_sai(monkeypatch):
    # Passo 48: Ollama aberto e modelo instalado — nenhum SystemExit.
    monkeypatch.setattr(diagnostico, "checar_ollama",
                        lambda: (diagnostico.OK, "Ollama rodando"))
    monkeypatch.setattr(diagnostico, "checar_modelo",
                        lambda: (diagnostico.OK, "modelo instalado"))
    main._checar_ollama_ou_saia()


def test_refazer_notas_apaga_notas_parciais(tmp_path, monkeypatch):
    # Passo 76: `--refazer notas` apaga notas_parciais.json para que todos os
    # blocos sejam refeitos.
    monkeypatch.chdir(tmp_path)
    video = tmp_path / "videos" / "v.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video")
    pasta = main.pasta_do_video(video)
    (pasta / "notas_parciais.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(main, "_rodar_etapa", lambda etapa, v: None)

    main.processar_video(video, refazer="notas")

    assert not (pasta / "notas_parciais.json").exists()