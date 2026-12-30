"""Teste do Passo 29: corte manual em revisar.py e métricas em avaliacao.py
(taxa só da IA, momentos perdidos, % de ajuste e motivos de descarte).
Passo 50: motivo "desinteressante" e aprovados/descartados por categoria."""

import pytest

# Passo 41: no CI só existem pytest e numpy — sem gradio o arquivo é pulado em
# vez de falhar.
pytest.importorskip("gradio")

from clipador.avaliacao import (
    executar,
    _contar,
    _contar_por_categoria,
    _momentos_perdidos,
    _motivos_escritos,
    _texto_motivos,
    _percentual_ajuste,
)
from clipador.revisar import MOTIVOS_DESCARTE, _corte_manual
from clipador.util import ler_json, salvar_json


def _corte(id_: int, inicio: float, fim: float, status: str = "pendente", **extras):
    corte = {
        "id": id_,
        "inicio": inicio,
        "fim": fim,
        "nota": 8,
        "motivo": "motivo",
        "status": status,
        "arquivo": None,
        "titulo": None,
        "descricao": None,
        "tags": [],
    }
    corte.update(extras)
    return corte


def test_corte_manual_tem_origem_manual_aprovado_nota_10():
    corte = _corte_manual(7, 10.0, 20.0, "gate final")
    assert corte["origem"] == "manual"
    assert corte["status"] == "aprovado"
    assert corte["nota"] == 10
    assert corte["motivo"] == "gate final"
    assert corte["id"] == 7
    assert corte["inicio"] == 10.0
    assert corte["fim"] == 20.0


def test_lista_de_motivos_de_descarte():
    # Passo 50: "desinteressante" entrou, mantendo "sem graça".
    assert MOTIVOS_DESCARTE == ["sem graça", "desinteressante", "começa tarde",
                                "termina cedo", "longo demais", "repetido",
                                "outro"]


def test_contar_ignora_cortes_manuais():
    cortes = [
        _corte(1, 0.0, 10.0, "aprovado"),
        _corte(2, 10.0, 20.0, "descartado"),
        _corte(3, 20.0, 30.0, "pendente"),
        _corte(4, 30.0, 40.0, "aprovado", origem="manual"),
    ]
    contagem = _contar(cortes)
    assert contagem == {"aprovado": 1, "descartado": 1, "pendente": 1}


def test_contar_por_categoria():
    # Passo 50: aprovados/descartados por categoria; manual fica fora,
    # pendente não conta e corte sem categoria (antigo) é "engracado".
    cortes = [
        _corte(1, 0.0, 10.0, "aprovado", categoria="engracado"),
        _corte(2, 10.0, 20.0, "aprovado", categoria="interessante"),
        _corte(3, 20.0, 30.0, "descartado", categoria="interessante"),
        _corte(4, 30.0, 40.0, "descartado"),
        _corte(5, 40.0, 50.0, "pendente", categoria="engracado"),
        _corte(6, 50.0, 60.0, "aprovado", origem="manual"),
    ]
    assert _contar_por_categoria(cortes) == {
        "engracado": {"aprovado": 1, "descartado": 1},
        "interessante": {"aprovado": 1, "descartado": 1},
    }


def test_percentual_ajuste_e_momentos_perdidos():
    cortes = [
        _corte(1, 0.0, 10.0, "aprovado", ajustado_manualmente=True),
        _corte(2, 10.0, 20.0, "aprovado"),
        _corte(3, 20.0, 30.0, "descartado"),
        _corte(4, 30.0, 40.0, "aprovado", origem="manual"),
    ]
    # 1 ajustado entre 3 cortes da IA.
    assert _percentual_ajuste(cortes) == 1 / 3
    assert _momentos_perdidos(cortes) == 1
    # Só manual: sem cortes da IA, percentual é None.
    so_manual = [_corte(1, 0.0, 10.0, "aprovado", origem="manual")]
    assert _percentual_ajuste(so_manual) is None
    assert _momentos_perdidos(so_manual) == 1


def test_motivos_escritos_separa_aprovados_e_descartados():
    # Passo 77: lista os motivos escritos; `motivo_usuario` vale para os dois
    # status e os campos antigos (`motivo_descarte`/`motivo_texto`) também
    # contam como motivo do usuário.
    cortes = [
        _corte(1, 0.0, 10.0, "aprovado", motivo_usuario="muito engraçado"),
        _corte(2, 10.0, 20.0, "descartado", motivo_usuario="longo demais"),
        _corte(3, 20.0, 30.0, "descartado", motivo_descarte="outro",
               motivo_texto="já vi esse jogo"),
        _corte(4, 30.0, 40.0, "aprovado"),  # sem motivo escrito
        _corte(5, 40.0, 50.0, "pendente", motivo_usuario="nem decidir"),
    ]
    assert _motivos_escritos(cortes) == {
        "aprovado": ["muito engraçado"],
        "descartado": ["longo demais", "outro: já vi esse jogo"],
    }


def test_texto_motivos_lista_escritos():
    motivos = {"aprovado": ["bom"], "descartado": ["chato", "longo"]}
    texto = _texto_motivos(motivos)
    assert 'aprovados: "bom"' in texto
    assert '"chato"' in texto and '"longo"' in texto
    assert _texto_motivos({"aprovado": [], "descartado": []}) == "nenhum"


def test_executar_imprime_taxa_so_da_ia_e_demais_metricas(
        tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    pasta = tmp_path / "saida" / "video1"
    pasta.mkdir(parents=True)
    cortes = [
        _corte(1, 0.0, 10.0, "aprovado", categoria="engracado"),
        _corte(2, 10.0, 20.0, "descartado", motivo_descarte="começa tarde",
               categoria="interessante"),
        _corte(3, 20.0, 30.0, "aprovado", origem="manual", motivo="melhor momento"),
        _corte(4, 30.0, 40.0, "pendente"),
    ]
    salvar_json(pasta / "cortes.json", cortes)

    executar()
    texto = capsys.readouterr().out

    assert "video1:" in texto
    # Taxa só da IA: 1 aprovado / (1 aprovado + 1 descartado) = 50%.
    assert "taxa=50%" in texto
    assert "manuais=1" in texto
    assert "ajuste=0%" in texto
    # Passo 77: o motivo antigo aparece na lista de descartados.
    assert 'descartados: "começa tarde"' in texto
    # Passo 50: aprovados/descartados por categoria (manual e pendente fora).
    assert "por_categoria=engracado 1/0, interessante 0/1" in texto
    assert "TOTAL:" in texto
    assert "taxa=50%" in texto
    assert "manuais=1" in texto
    assert "por_categoria=engracado 1/0, interessante 0/1" in texto
    # O cortes.json não foi alterado pela avaliação.
    assert ler_json(pasta / "cortes.json") == cortes
