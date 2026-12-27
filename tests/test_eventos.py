"""Testes do Passo 35 em eventos.py: sem classe de risada no class map, não se
chama `max()` em lista vazia; cada RISADA grava `confianca`."""

import numpy as np

from clipador.eventos import _detectar_risadas


class _Scores:
    """Envolve um ndarray para imitar o retorno do YAMNet."""

    def __init__(self, dados):
        self._dados = dados

    def numpy(self):
        return self._dados


class _ModeloFalso:
    """Modelo falso: devolve os scores fixos informados."""

    def __init__(self, scores):
        self._scores = scores

    def __call__(self, pedaco):
        return _Scores(self._scores), None, None


def test_sem_classe_de_risada_nao_chama_max_em_lista_vazia():
    scores = np.zeros((2, 3))
    modelo = _ModeloFalso(scores)
    eventos = _detectar_risadas(modelo, ["a", "b", "c"], set(),
                                [(0.0, np.zeros(16000))], 16000)
    assert eventos == []


def test_risada_grava_confianca():
    scores = np.zeros((2, 3))
    scores[0, 1] = 0.7   # classe de risada acima do limite (0.3)
    scores[1, 2] = 0.1   # abaixo do limite: não vira evento
    modelo = _ModeloFalso(scores)
    eventos = _detectar_risadas(modelo, ["a", "risada", "c"], {1},
                                [(0.0, np.zeros(16000))], 16000)
    assert len(eventos) == 1
    assert eventos[0]["tipo"] == "RISADA"
    assert eventos[0]["confianca"] == 0.7