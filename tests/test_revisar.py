"""Passos 36 e 37: correção do texto das falas e revisão rápida."""

import pytest

pytest.importorskip("gradio")

from clipador.revisar import (  # noqa: E402
    _contador,
    _indices_visiveis,
    _mudou_tempos,
    _parsear_linha,
    _proximo_pendente,
    _redistribuir_palavras,
    _rotulos,
    _segmentos_do_corte,
    _validar_manual,
)


def test_parsear_linha():
    assert _parsear_linha("[1.5s -> 3.0s] ola tudo bem") == (1.5, 3.0, "ola tudo bem")
    assert _parsear_linha("linha quebrada") is None


def test_segmentos_do_corte_filtra_pelos_tempos():
    transcricao = {"segmentos": [
        {"inicio": 0.0, "fim": 2.0, "texto": "a"},
        {"inicio": 2.0, "fim": 4.0, "texto": "b"},
        {"inicio": 4.0, "fim": 6.0, "texto": "c"},
    ]}
    corte = {"inicio": 1.0, "fim": 5.0}
    assert [s["texto"] for s in _segmentos_do_corte(corte, transcricao)] == ["a", "b", "c"]


def test_redistribuir_palavras_proporcional_ao_tamanho():
    seg = {"inicio": 0.0, "fim": 3.0, "texto": "aa b",
           "palavras": [{"inicio": 0.0, "fim": 1.0, "palavra": " aa"},
                        {"inicio": 1.0, "fim": 2.0, "palavra": " b"}]}
    _redistribuir_palavras(seg)
    palavras = seg["palavras"]
    assert [p["palavra"] for p in palavras] == [" aa", " b"]
    # "aa" tem peso 3 e "b" peso 2 -> 1.8s e 1.2s de duracao.
    assert abs(palavras[0]["fim"] - 1.8) < 0.01
    assert abs(palavras[1]["fim"] - 3.0) < 0.01


def test_redistribuir_palavras_sem_texto_limpa_a_lista():
    seg = {"inicio": 0.0, "fim": 2.0, "texto": "   ", "palavras": [{"x": 1}]}
    _redistribuir_palavras(seg)
    assert seg["palavras"] == []


# Passo 37: revisão rápida (filtros, ordenação, contador e rótulos).

CORTES = [
    {"id": 1, "inicio": 0.0, "fim": 10.0, "nota": 8, "status": "pendente",
     "titulo": "A"},
    {"id": 2, "inicio": 10.0, "fim": 20.0, "nota": 5, "status": "aprovado",
     "titulo": "B"},
    {"id": 3, "inicio": 20.0, "fim": 30.0, "nota": 9, "status": "descartado",
     "titulo": None},
]


def test_indices_visiveis_todos_mostra_tudo():
    assert _indices_visiveis(CORTES, "todos", 0, False) == [0, 1, 2]


def test_indices_visiveis_filtra_por_status():
    assert _indices_visiveis(CORTES, "pendente", 0, False) == [0]
    assert _indices_visiveis(CORTES, "aprovado", 0, False) == [1]


def test_indices_visiveis_filtra_por_nota_minima():
    assert _indices_visiveis(CORTES, "todos", 6, False) == [0, 2]
    assert _indices_visiveis(CORTES, "todos", 10, False) == []


def test_indices_visiveis_ordena_por_nota_maior_primeiro():
    assert _indices_visiveis(CORTES, "todos", 0, True) == [2, 0, 1]


def test_indices_visiveis_combina_status_nota_e_ordem():
    # Só aprovados com nota >= 5: índice 1 (nota 5).
    assert _indices_visiveis(CORTES, "aprovado", 5, False) == [1]
    # Descartados com nota >= 9: índice 2 (nota 9).
    assert _indices_visiveis(CORTES, "descartado", 9, False) == [2]


def test_contador_conta_somente_pendentes():
    assert _contador(CORTES) == "1 pendente(s) de 3 corte(s)"


def test_rotulos_usam_indices_passados():
    rotulos = _rotulos(CORTES, [2, 0])
    assert [r[1] for r in rotulos] == [2, 0]
    # O rótulo do corte 3 (sem título) mostra "(sem título)".
    assert "(sem título)" in rotulos[0][0]
    # O rótulo inclui id, duração e status.
    assert "10.0s" in rotulos[1][0]
    assert "pendente" in rotulos[1][0]


def test_proximo_pendente_volta_ao_comeco():
    # Todos pendentes: depois do último volta ao primeiro.
    cortes = [dict(c, status="pendente") for c in CORTES]
    assert _proximo_pendente(cortes, 2, [0, 1, 2]) == 0


def test_proximo_pendente_ignora_fora_do_filtro():
    # índice 1 fora dos visíveis [0, 2] -> devolve ele mesmo.
    assert _proximo_pendente(CORTES, 1, [0, 2]) == 1


def test_proximo_pendente_pula_nao_pendentes():
    # índice 0 pendente; o 1 é aprovado; o 2 é pendente -> vai ao 2.
    cortes = [dict(c) for c in CORTES]
    cortes[0]["status"] = "pendente"
    cortes[1]["status"] = "aprovado"
    cortes[2]["status"] = "pendente"
    assert _proximo_pendente(cortes, 0, [0, 1, 2]) == 2


def test_mudou_tempos_ignora_arredondamento():
    # Passo 44: mudanças de até 0.05s (arredondamento da tela) não contam.
    corte = {"inicio": 10.0, "fim": 20.0}
    assert not _mudou_tempos(corte, 10.0, 20.0)
    assert not _mudou_tempos(corte, 10.04, 19.97)


def test_mudou_tempos_detecta_ajuste_real():
    # Passo 44: acima da tolerância conta como mudança.
    corte = {"inicio": 10.0, "fim": 20.0}
    assert _mudou_tempos(corte, 10.1, 20.0)
    assert _mudou_tempos(corte, 10.0, 20.3)


# --- Passo 53: validação dos tempos do corte manual ------------------------

def test_validar_manual_aceita_tempos_validos():
    assert _validar_manual(5.0, 10.0, 100.0) is None
    # Fim exatamente no fim do vídeo também vale.
    assert _validar_manual(90.0, 100.0, 100.0) is None


def test_validar_manual_recusa_fim_alem_do_video():
    erro = _validar_manual(5.0, 120.0, 100.0)
    assert erro is not None
    assert "120.00s" in erro  # o fim pedido
    assert "100.00s" in erro  # o limite do vídeo


def test_validar_manual_recusa_tempos_fora_de_0_ate_fim():
    assert _validar_manual(10.0, 5.0, 100.0) is not None   # início > fim
    assert _validar_manual(5.0, 5.0, 100.0) is not None    # início == fim
    assert _validar_manual(-1.0, 5.0, 100.0) is not None   # início negativo