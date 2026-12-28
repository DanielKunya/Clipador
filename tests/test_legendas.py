"""Passo 36: agrupamento por pausa e destaque palavra a palavra nas legendas.
Passo 56: `executar` apaga os verticais de execuções anteriores."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pysubs2 = pytest.importorskip("pysubs2")

import clipador.legendas as legendas  # noqa: E402
import clipador.util as util  # noqa: E402
from clipador.legendas import COR_AMARELO, _agrupar, _criar_ass  # noqa: E402
from clipador.util import salvar_json  # noqa: E402


def _palavras():
    """Cinco palavras seguidas, sem pausa grande entre elas."""
    return [
        (0.0, 0.5, "um"),
        (0.6, 1.0, "dois"),
        (1.1, 1.5, "tres"),
        (1.6, 2.0, "quatro"),
        (2.1, 2.5, "cinco"),
    ]


def test_agrupa_no_maximo_quatro_palavras():
    grupos = _agrupar(_palavras())
    assert [[p[2] for p in g] for g in grupos] == [
        ["um", "dois", "tres", "quatro"], ["cinco"]]


def test_novo_grupo_quando_a_pausa_passa_o_limite():
    palavras = [
        (0.0, 0.5, "um"),
        (0.6, 1.0, "dois"),
        # 1.0s de pausa depois de "dois" — passa de PAUSA_LEGENDA (0.8).
        (2.0, 2.5, "tres"),
        (2.6, 3.0, "quatro"),
    ]
    grupos = _agrupar(palavras)
    assert [[p[2] for p in g] for g in grupos] == [
        ["um", "dois"], ["tres", "quatro"]]


def test_destaque_um_evento_por_palavra_com_a_atual_em_amarelo(tmp_path):
    palavras = _palavras()[:3]
    transcricao = {"segmentos": [{
        "texto": "um dois tres",
        "palavras": [{"inicio": p[0], "fim": p[1], "palavra": " " + p[2]}
                     for p in palavras],
    }]}
    corte = {"inicio": 0.0, "fim": 5.0}
    caminho = _criar_ass(transcricao, corte, tmp_path)
    subs = pysubs2.SSAFile.load(str(caminho))
    # Um evento por palavra, não um por grupo.
    assert len(subs.events) == 3
    for j, evento in enumerate(subs.events):
        # Passo 46: a palavra sai em maiúsculas dentro do destaque amarelo.
        assert COR_AMARELO + palavras[j][2].upper() in evento.text


def test_destaque_so_pinta_a_palavra_atual(tmp_path):
    transcricao = {"segmentos": [{
        "texto": "um dois",
        "palavras": [{"inicio": 0.0, "fim": 0.5, "palavra": " um"},
                     {"inicio": 0.6, "fim": 1.0, "palavra": " dois"}],
    }]}
    corte = {"inicio": 0.0, "fim": 5.0}
    caminho = _criar_ass(transcricao, corte, tmp_path)
    subs = pysubs2.SSAFile.load(str(caminho))
    # Passo 46: no evento de "um", só "UM" está em amarelo; "DOIS" fica branco.
    texto = subs.events[0].text
    assert COR_AMARELO + "UM" in texto
    assert COR_AMARELO + "DOIS" not in texto
    # O segundo evento começa quando "dois" é falado.
    assert subs.events[1].start == 600


def test_passo46_palavras_em_maiusculas(tmp_path):
    transcricao = {"segmentos": [{
        "texto": "ola tudo bem",
        "palavras": [{"inicio": 0.0, "fim": 0.5, "palavra": " ola"},
                     {"inicio": 0.6, "fim": 1.0, "palavra": " tudo"},
                     {"inicio": 1.1, "fim": 1.5, "palavra": " bem"}],
    }]}
    corte = {"inicio": 0.0, "fim": 5.0}
    caminho = _criar_ass(transcricao, corte, tmp_path)
    subs = pysubs2.SSAFile.load(str(caminho))
    assert "OLA" in subs.events[0].text
    assert "TUDO" in subs.events[0].text
    assert "BEM" in subs.events[0].text
    # As tags de cor não foram alteradas pelo upper().
    assert "{\\c&H00FFFF&}" in subs.events[0].text


def test_passo46_grupo_novo_quando_passa_o_limite_de_letras():
    # Cada palavra tem 5 letras: "abcde fghij" = 11; entrar "klmno" daria 17
    # (ok); a próxima faria 23 > 22 -> grupo novo.
    palavras = [
        (0.0, 0.5, "abcde"),
        (0.6, 1.0, "fghij"),
        (1.1, 1.5, "klmno"),
        (1.6, 2.0, "pqrst"),
        (2.1, 2.5, "uvwx"),
    ]
    grupos = _agrupar(palavras)
    assert [[p[2] for p in g] for g in grupos] == [
        ["abcde", "fghij", "klmno"], ["pqrst", "uvwx"]]


# --- Passo 56: executar apaga verticais antigos ------------------------------

def _preparar_pasta(pasta: Path) -> Path:
    """cortes.json + transcricao.json + um clipe existente; devolve o clipe."""
    clipe = pasta / "clipe.mp4"
    clipe.write_bytes(b"x")
    salvar_json(pasta / "cortes.json", [
        {"id": 1, "status": "aprovado", "arquivo": str(clipe),
         "inicio": 0.0, "fim": 5.0},
        {"id": 2, "status": "descartado", "arquivo": str(clipe),
         "inicio": 0.0, "fim": 5.0},
    ])
    salvar_json(pasta / "transcricao.json", {"duracao": 5.0, "segmentos": []})
    return clipe


def test_executar_apaga_verticais_de_execucoes_anteriores(tmp_path, monkeypatch):
    # Passo 56: corte_002 (não aprovado mais) some; corte_001 é regravado;
    # arquivos que não são corte_*.mp4 ficam.
    clipe = _preparar_pasta(tmp_path)
    verticais = tmp_path / "verticais"
    verticais.mkdir()
    (verticais / "corte_001.mp4").write_bytes(b"velho")
    (verticais / "corte_002.mp4").write_bytes(b"velho")
    (verticais / "outro.txt").write_text("nao eh corte")

    comandos = []

    def falso_run(cmd, **kwargs):
        # FFmpeg falso: grava o arquivo de destino (o .tmp.mp4) com conteúdo.
        comandos.append(cmd)
        Path(cmd[-1]).write_bytes(b"novo")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(legendas.subprocess, "run", falso_run)
    monkeypatch.setattr(util, "tem_nvenc", lambda: True)

    legendas.executar(tmp_path / "video.mp4", tmp_path)

    assert (verticais / "corte_001.mp4").exists()
    assert not (verticais / "corte_002.mp4").exists()
    assert (verticais / "outro.txt").exists()
    assert (verticais / "corte_001.mp4").read_bytes() == b"novo"
    # Passo 56: o codec vem de util._args_codec (aqui, com NVENC).
    cmd = comandos[0]
    assert "-c:v" in cmd and "h264_nvenc" in cmd
    assert "-c:a" in cmd and cmd[cmd.index("-c:a") + 1] == "copy"


def test_executar_avisa_corte_sem_clipe(tmp_path, monkeypatch, capsys):
    # Passo 19 continua valendo: corte aprovado sem arquivo pula com aviso.
    _preparar_pasta(tmp_path)
    salvar_json(tmp_path / "cortes.json", [
        {"id": 1, "status": "aprovado", "arquivo": None,
         "inicio": 0.0, "fim": 5.0},
    ])

    def explode(cmd, **kwargs):
        raise AssertionError("não deveria chamar o FFmpeg sem clipe")

    monkeypatch.setattr(legendas.subprocess, "run", explode)

    legendas.executar(tmp_path / "video.mp4", tmp_path)
    assert "AVISO: corte 1 sem clipe" in capsys.readouterr().out