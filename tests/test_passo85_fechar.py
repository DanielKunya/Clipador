"""Passo 85: a semântica do botão "Fechar" — no editor, volta para a tela
de processamento (sem encerrar nada); na tela de processamento, fecha o
programa de vez (servidor, `main.py` e ffmpeg). Os testes de trás conferem
o reforço do `encerrar_servidor` (mata a própria árvore, levando os ffmpeg
lançados direto pelo servidor, sem deixar órfãos); os de frente são
estáticos, no padrão dos Passos 78/81."""

import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

pytest.importorskip("fastapi")

from clipador import servidor  # noqa: E402

PASTA_WEB = RAIZ / "clipador" / "web"


def _ler(nome: str) -> str:
    return (PASTA_WEB / nome).read_text(encoding="utf-8")


def _corpo_da_funcao(codigo: str, nome: str) -> str:
    """Extrai o corpo `function nome(...) { ... }` contando chaves. O JS do
    projeto não tem chaves dentro de strings, então a contagem é segura."""
    inicio = codigo.index("function " + nome + "(")
    abertura = codigo.index("{", inicio)
    profundidade = 0
    for posicao in range(abertura, len(codigo)):
        if codigo[posicao] == "{":
            profundidade += 1
        elif codigo[posicao] == "}":
            profundidade -= 1
            if profundidade == 0:
                return codigo[abertura:posicao + 1]
    raise AssertionError(f"a função {nome} não fecha")


# --- de trás: encerrar leva a árvore inteira ---------------------------------

def test_encerrar_mata_a_propria_arvore_mesmo_sem_pipeline(monkeypatch):
    """Sem pipeline rodando, o encerrar ainda mata a árvore do servidor —
    os ffmpeg diretos (proxy, quadro, exportação) não ficam órfãos."""
    kills = []
    saida = {}
    monkeypatch.setattr(servidor, "_PROCESSOS", {})
    monkeypatch.setattr(servidor, "_matar_pid", kills.append)
    monkeypatch.setattr(servidor.os, "_exit",
                        lambda codigo: saida.update(codigo=codigo))
    servidor.encerrar_servidor()
    assert kills == [os.getpid()]
    assert saida == {"codigo": 0}


def test_encerrar_mata_pipeline_e_depois_a_propria_arvore(monkeypatch):
    """Com pipeline vivo: primeiro os pids de `main.py`, depois a árvore
    própria (a ordem não importa para o `taskkill /T`, mas o registro sim)."""
    kills = []
    saida = {}

    class _ProcFalso:
        pid = 42

        def poll(self):
            return None  # ainda rodando

    monkeypatch.setattr(servidor, "_PROCESSOS", {"a.mp4": _ProcFalso()})
    monkeypatch.setattr(servidor, "_matar_pid", kills.append)
    monkeypatch.setattr(servidor.os, "_exit",
                        lambda codigo: saida.update(codigo=codigo))
    servidor.encerrar_servidor()
    assert kills == [42, os.getpid()]
    assert saida == {"codigo": 0}


# --- de frente: os dois botões "Fechar" --------------------------------------

def test_fechar_editor_volta_para_processamento_sem_encerrar():
    codigo = _ler("comum.js")
    corpo = _corpo_da_funcao(codigo, "fecharEditor")
    assert 'mostrarTela("tela-processamento")' in corpo
    assert "aoVoltarProcessamento" in corpo
    # Fechar no editor NÃO pode chamar o encerramento.
    assert "pedirParaEncerrar" not in corpo
    # O botão do editor está ligado a `fecharEditor` (não mais ao POST).
    assert 'btnEditor.addEventListener("click", fecharEditor)' in codigo


def test_fechar_processamento_continua_encerrando_de_ver():
    codigo = _ler("comum.js")
    # Continua com a confirmação enquanto processa (bandeira do Passo 80)
    # e com o POST de encerramento do Passo 75.
    assert "window.processamentoAtivo" in codigo
    assert 'fetch("/api/encerrar", { method: "POST" })' in codigo
    assert 'btnProcessamento.addEventListener("click"' in codigo
    assert "pedirParaEncerrar();" in codigo


def test_ao_voltar_processamento_nao_reabre_o_editor():
    codigo = _ler("processamento.js")
    corpo = _corpo_da_funcao(codigo, "aoVoltarProcessamento")
    # Re-renderiza etapas e log...
    assert "renderizarEtapas" in corpo
    assert "mostrarLog" in corpo
    # ...sem nunca abrir o editor de novo (nem por `terminarComSucesso`).
    assert "abrirTelaEditor" not in corpo
    assert "terminarComSucesso" not in corpo
    # Se o processamento ainda roda, retoma a sondagem; se parou, não liga.
    assert "comecarSondagem" in corpo
    assert "pararSondagem" in corpo