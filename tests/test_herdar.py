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


# --- Passo 52 -------------------------------------------------------------

def test_manual_e_sempre_copiado_mesmo_sem_avaliacao(tmp_path):
    # Manual pendente: não casa com nada e ainda assim é sempre copiado.
    velho = _corte(1, 500.0, 510.0, status="pendente", origem="manual")
    novo = _corte(1, 100.0, 110.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 2
    manual = [c for c in resultado if c.get("origem") == "manual"]
    assert len(manual) == 1
    assert manual[0]["inicio"] == 500.0


def test_novo_sobre_manual_aprovado_e_removido(tmp_path):
    # Novo sobrepõe 8 de 8 segundos (100%) do manual aprovado: sai da lista.
    velho = _corte(1, 100.0, 110.0, status="aprovado", origem="manual")
    novo = _corte(1, 101.0, 109.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 1
    assert resultado[0].get("origem") == "manual"
    assert resultado[0]["inicio"] == 100.0


def test_manual_descartado_nao_apaga_novo_e_continua_na_lista(tmp_path):
    # Manual DESCARTADO não remove o novo (só remove se for aprovado).
    velho = _corte(1, 100.0, 110.0, status="descartado", origem="manual")
    novo = _corte(1, 105.0, 115.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 2
    assert any(c.get("origem") == "manual" for c in resultado)
    assert any(c["inicio"] == 105.0 for c in resultado)


def test_manual_nao_casa_e_nao_transfere_status(tmp_path):
    # Manual NÃO entra no casamento: com sobreposição de 40% (4s de 10s) o
    # novo não é removido e também não herda o status do manual.
    velho = _corte(1, 100.0, 110.0, status="aprovado", origem="manual",
                   motivo="engraçado demais")
    novo = _corte(1, 106.0, 116.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 2
    novo_final = [c for c in resultado if c.get("origem") != "manual"][0]
    assert novo_final["status"] == "pendente"


def test_herda_categoria_motivo_e_textos_editados(tmp_path):
    velho = _corte(1, 100.0, 110.0, status="descartado",
                   categoria="interessante", motivo_descarte="longo",
                   motivo_texto="demorou demais", inicio_ia=99.0, fim_ia=111.0,
                   textos_editados=True, titulo="Título bom",
                   descricao="Descrição boa", tags=["a", "b"])
    novo = _corte(1, 101.0, 109.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 1
    corte = resultado[0]
    assert corte["categoria"] == "interessante"
    assert corte["motivo_descarte"] == "longo"
    assert corte["motivo_texto"] == "demorou demais"
    assert corte["inicio_ia"] == 99.0
    assert corte["fim_ia"] == 111.0
    assert corte["textos_editados"] is True
    assert corte["titulo"] == "Título bom"
    assert corte["descricao"] == "Descrição boa"
    assert corte["tags"] == ["a", "b"]


def test_herda_motivo_usuario_e_marcas(tmp_path):
    # Passo 77: o motivo escrito pelo usuário e as marcas herdam junto com o
    # status; o `motivo` da IA nunca é sobrescrito.
    velho = _corte(1, 100.0, 110.0, status="aprovado",
                   motivo_usuario="muito engraçado",
                   marcas=["engracado", "interessante"])
    novo = _corte(1, 101.0, 109.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    corte = resultado[0]
    assert corte["motivo_usuario"] == "muito engraçado"
    assert corte["marcas"] == ["engracado", "interessante"]
    # O motivo da IA continua sendo o do corte novo.
    assert corte["motivo"] == "motivo"


def test_sem_textos_editados_nao_hera_textos(tmp_path):
    velho = _corte(1, 100.0, 110.0, status="aprovado", categoria="engracado")
    novo = _corte(1, 101.0, 109.0)
    _preparar(tmp_path, [velho], [novo])

    _herdar_status(tmp_path)

    resultado = ler_json(tmp_path / "cortes.json")
    assert len(resultado) == 1
    corte = resultado[0]
    assert corte["categoria"] == "engracado"
    assert "textos_editados" not in corte