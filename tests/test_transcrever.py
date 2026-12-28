"""Passo 56: as quatro configurações que afetam áudio/transcrição (MODELO_WHISPER,
IDIOMA, VOCABULARIO, FAIXAS_AUDIO) são gravadas em `config_usada.json` quando a
transcrição é feita; se mudarem depois, o Clipador avisa para usar
`--refazer audio`."""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import config  # noqa: E402
import clipador.transcrever as transcrever  # noqa: E402
from clipador.util import salvar_json  # noqa: E402


def test_config_usada_tem_as_quatro_chaves():
    usada = transcrever._config_usada()
    assert set(usada) == {"MODELO_WHISPER", "IDIOMA", "VOCABULARIO", "FAIXAS_AUDIO"}
    assert usada["MODELO_WHISPER"] == config.MODELO_WHISPER
    assert usada["IDIOMA"] == config.IDIOMA
    assert usada["VOCABULARIO"] == config.VOCABULARIO
    assert usada["FAIXAS_AUDIO"] == list(config.FAIXAS_AUDIO)
    # FAIXAS_AUDIO é uma cópia: mexer na gravada não encosta na config.
    usada["FAIXAS_AUDIO"].append(9)
    assert 9 not in config.FAIXAS_AUDIO


def test_sem_config_usada_nao_avisar(tmp_path, capsys):
    # Primeira execução: ainda não há `config_usada.json`, nada a avisar.
    assert transcrever._avisar_config_mudou(tmp_path) is False
    assert capsys.readouterr().out == ""


def test_config_igual_nao_avisar(tmp_path, capsys):
    salvar_json(tmp_path / "config_usada.json", transcrever._config_usada())
    assert transcrever._avisar_config_mudou(tmp_path) is False
    assert capsys.readouterr().out == ""


def test_config_mudou_avisar_para_refazer_audio(tmp_path, monkeypatch, capsys):
    salvar_json(tmp_path / "config_usada.json", transcrever._config_usada())
    monkeypatch.setattr(config, "IDIOMA", "en")
    assert transcrever._avisar_config_mudou(tmp_path) is True
    saida = capsys.readouterr().out
    assert ("AVISO: MODELO_WHISPER, IDIOMA, VOCABULARIO ou FAIXAS_AUDIO "
            "mudaram desde a última transcrição.") in saida
    assert "AVISO: use `--refazer audio` para aproveitar as mudanças." in saida


def test_mudanca_so_na_faixa_de_audio_tambem_avisar(tmp_path, monkeypatch):
    salvar_json(tmp_path / "config_usada.json", transcrever._config_usada())
    monkeypatch.setattr(config, "FAIXAS_AUDIO", [0, 1])
    assert transcrever._avisar_config_mudou(tmp_path) is True


def test_config_usada_corrompida_nao_avisar(tmp_path, capsys):
    # JSON quebrado não pode explodir o processamento: segue sem avisar.
    (tmp_path / "config_usada.json").write_text("{isso nao e json", encoding="utf-8")
    assert transcrever._avisar_config_mudou(tmp_path) is False
    assert capsys.readouterr().out == ""


def test_executar_para_quando_a_transcricao_ja_existe(tmp_path, monkeypatch, capsys):
    # Passo 56: com `transcricao.json` na pasta, `executar` só avisa sobre a
    # configuração e sai — o faster_whisper nem deve ser importado.
    transcricao = tmp_path / "transcricao.json"
    salvar_json(transcricao, {"duracao": 1.0, "segmentos": []})
    avisos = []
    monkeypatch.setattr(transcrever, "_avisar_config_mudou",
                        lambda pasta: avisos.append(pasta) or False)

    class _Proibido:
        def __getattr__(self, nome):
            raise AssertionError("faster_whisper não deveria ser importado")

    monkeypatch.setitem(sys.modules, "faster_whisper", _Proibido())

    transcrever.executar(tmp_path / "video.mp4", tmp_path)
    assert avisos == [tmp_path]
    assert f"Transcrição já existe: {transcricao}" in capsys.readouterr().out


def test_main_avisa_de_config_mudou_sem_rodar_etapa_nenhuma(tmp_path, monkeypatch):
    # Passo 56 no pipeline: vídeo com transcrição + tudo concluído →
    # `processar_video` avisa, pula todas as etapas e escreve concluido.txt.
    import main
    monkeypatch.chdir(tmp_path)  # `pasta_do_video` usa `saida/<stem>` relativo
    video = tmp_path / "videos" / "jogo.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video")
    pasta = tmp_path / "saida" / "jogo"
    pasta.mkdir(parents=True)
    salvar_json(pasta / "transcricao.json", {"duracao": 1.0, "segmentos": []})
    salvar_json(pasta / "progresso.json",
                {etapa: "concluido" for etapa in main.ETAPAS})

    avisos = []
    rodadas = []
    monkeypatch.setattr(main, "_avisar_config_mudou",
                        lambda p: avisos.append(p) or False)
    monkeypatch.setattr(main, "_rodar_etapa",
                        lambda etapa, v: rodadas.append(etapa))

    resultado = main.processar_video(video)
    # `pasta_do_video` devolve o caminho relativo `saida/<stem>`.
    assert avisos == [Path("saida") / "jogo"]
    assert rodadas == []
    assert (pasta / "concluido.txt").exists()
    assert resultado == {"tempos": {}, "cortes": 0}
