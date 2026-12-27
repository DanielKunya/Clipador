"""Teste do Passo 26: herança de status/avaliação, cortes aprovados sem
equivalente novo e renumeração dos ids por ordem de `inicio`."""

from clipador.util import ler_json, salvar_json
from main import _herdar_status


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


def _preparar(tmp_path, anteriores, novos):
    salvar_json(tmp_path / "cortes_anterior.json", anteriores)
    salvar_json(tmp_path / "cortes.json", novos)


def test_herda_status_e_campos_de_avaliacao(tmp_path):
    # Velho ajustado na mão: os tempos salvos são os ajustados (102-108).
    velho = _corte(1, 102.0, 108.0, status="aprovado",
                   avaliado_em="2026-01-01T10:00:00", ajustado_manualmente=True)
    # Novo sobrepõe 6 de 8 segundos (75% > 50%).
    novo = _corte(1, 101.0, 109.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 1
    assert resultado[0]["status"] == "aprovado"
    assert resultado[0]["avaliado_em"] == "2026-01-01T10:00:00"
    assert resultado[0]["ajustado_manualmente"] is True
    # Como foi ajustado na mão, herda também os tempos.
    assert resultado[0]["inicio"] == 102.0
    assert resultado[0]["fim"] == 108.0


def test_sem_ajuste_manual_nao_muda_tempos(tmp_path):
    velho = _corte(1, 100.0, 110.0, status="descartado",
                   avaliado_em="2026-01-01T10:00:00")
    novo = _corte(1, 101.0, 109.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 1
    assert resultado[0]["status"] == "descartado"
    assert resultado[0]["ajustado_manualmente"] is False
    # Sem ajuste manual, os tempos do novo são mantidos.
    assert resultado[0]["inicio"] == 101.0
    assert resultado[0]["fim"] == 109.0


def test_aprovado_sem_equivalente_continua_na_lista(tmp_path):
    velho = _corte(1, 500.0, 510.0, status="aprovado")
    novo = _corte(1, 100.0, 110.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 2
    mantido = [c for c in resultado if c["inicio"] == 500.0]
    assert len(mantido) == 1
    assert mantido[0]["status"] == "aprovado"


def test_descartado_sem_equivalente_nao_volta(tmp_path):
    velho = _corte(1, 500.0, 510.0, status="descartado")
    novo = _corte(1, 100.0, 110.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 1
    assert resultado[0]["inicio"] == 100.0


def test_ids_renumerados_por_inicio(tmp_path):
    velho = _corte(7, 500.0, 510.0, status="aprovado")  # sem equivalente: continua
    novos = [
        _corte(3, 300.0, 310.0),
        _corte(1, 100.0, 110.0),
        _corte(2, 200.0, 210.0),
    ]
    _preparar(tmp_path, [velho], novos)

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert [c["inicio"] for c in resultado] == [100.0, 200.0, 300.0, 500.0]
    assert [c["id"] for c in resultado] == [1, 2, 3, 4]