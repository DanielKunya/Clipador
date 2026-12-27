"""Passos 7, 15 e 35: detecta risadas (YAMNet) e gritos (RMS) e salva
`eventos.json`. Passo 35: cada RISADA grava `confianca`; sem classe de risada
no class map, não se chama `max()` em lista vazia."""

from pathlib import Path

import numpy as np

import config
from clipador.util import cli, salvar_json

# Cada linha de `scores` do YAMNet avança 0,48 s e cobre 0,96 s (plano, Passo 7).
AVANCO_SEGUNDOS = 0.48
COBERTURA_SEGUNDOS = 0.96
PEDACO_SEGUNDOS = 60
LIMITE_RISADA = 0.3
FATOR_GRITO = 2.5
CLASSES_RISADA = ["Laughter", "Giggle", "Snicker", "Belly laugh", "Chuckle, chortle"]


def _nomes_classes(modelo) -> list[str]:
    """Lê os nomes das classes do CSV em `modelo.class_map_path().numpy()`."""
    import csv
    import io

    import tensorflow as tf

    caminho = modelo.class_map_path().numpy().decode("utf-8")
    conteudo = tf.io.read_file(caminho).numpy().decode("utf-8")
    leitor = csv.DictReader(io.StringIO(conteudo))
    return [linha["display_name"] for linha in leitor]


def _unir_eventos(eventos: list[dict], gap: float = 1.0) -> list[dict]:
    """Une eventos do mesmo tipo separados por menos de `gap` segundos."""
    eventos = sorted(eventos, key=lambda e: (e["tipo"], e["inicio"]))
    unidos = []
    for ev in eventos:
        if unidos and unidos[-1]["tipo"] == ev["tipo"] and ev["inicio"] - unidos[-1]["fim"] < gap:
            unidos[-1]["fim"] = max(unidos[-1]["fim"], ev["fim"])
        else:
            unidos.append(dict(ev))
    return unidos


def _detectar_risadas(modelo, nomes: list[str], indices_risada: set[int],
                      pedacos: list[tuple[float, np.ndarray]], sr: int) -> list[dict]:
    eventos = []
    if not indices_risada:
        # Passo 35: sem classe de risada, não chama max() em lista vazia.
        return eventos
    colunas = list(indices_risada)  # numpy não indexa com set
    for pedaco_inicio, pedaco in pedacos:
        scores, _, _ = modelo(pedaco)
        scores = scores.numpy()
        for i in range(scores.shape[0]):
            confianca = float(scores[i, colunas].max())
            if confianca >= LIMITE_RISADA:
                inicio = pedaco_inicio + i * AVANCO_SEGUNDOS
                eventos.append({"inicio": round(inicio, 2),
                                "fim": round(inicio + COBERTURA_SEGUNDOS, 2),
                                "tipo": "RISADA",
                                # Passo 35: confiança da maior classe de risada.
                                "confianca": round(confianca, 3)})
    return eventos


def executar(video: Path, pasta: Path) -> None:
    caminho_eventos = pasta / "eventos.json"
    if caminho_eventos.exists():
        print(f"Eventos já existem: {caminho_eventos}")
        return

    import librosa
    import tensorflow_hub as hub

    wav = pasta / "audio.wav"
    y, sr = librosa.load(wav, sr=16000, mono=True)

    modelo = hub.load("https://tfhub.dev/google/yamnet/1")
    nomes = _nomes_classes(modelo)
    indices_risada = [nomes.index(nome) for nome in CLASSES_RISADA if nome in nomes]
    if not indices_risada:
        print("AVISO: nenhuma classe de risada encontrada no class map do YAMNet.")

    # Processa em pedaços de 60 s para não encher a memória.
    pedaco_frames = PEDACO_SEGUNDOS * sr
    pedacos = []
    for inicio_frame in range(0, len(y), pedaco_frames):
        pedaco = y[inicio_frame:inicio_frame + pedaco_frames]
        if len(pedaco) >= sr:  # ignora caudas curtas demais
            pedacos.append((inicio_frame / sr, pedaco))

    eventos = _detectar_risadas(modelo, nomes, indices_risada, pedacos, sr)

    # GRITO: RMS acima de média + 2,5 desvios padrão do vídeo inteiro.
    # rms usa hop de 160 amostras (10 ms a 16 kHz): tempo = indice * 160 / sr.
    hop = 160
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    limite = float(rms.mean() + FATOR_GRITO * rms.std())
    acima = rms > limite
    gritos = []
    i = 0
    while i < len(acima):
        if acima[i]:
            j = i
            while j < len(acima) and acima[j]:
                j += 1
            gritos.append({"inicio": round(i * hop / sr, 2),
                           "fim": round(j * hop / sr, 2),
                           "tipo": "GRITO"})
            i = j
        else:
            i += 1

    # Passo 15: só para GRITO — une picos separados por menos de
    # GRITO_UNIR_SEGUNDOS, descarta os menores que GRITO_DURACAO_MINIMA
    # e só então aplica a união geral (abaixo).
    gritos = _unir_eventos(gritos, gap=config.GRITO_UNIR_SEGUNDOS)
    gritos = [g for g in gritos
              if g["fim"] - g["inicio"] >= config.GRITO_DURACAO_MINIMA]
    eventos.extend(gritos)

    eventos = _unir_eventos(eventos)
    eventos.sort(key=lambda e: e["inicio"])
    salvar_json(caminho_eventos, eventos)
    risadas = sum(1 for e in eventos if e["tipo"] == "RISADA")
    gritos = sum(1 for e in eventos if e["tipo"] == "GRITO")
    print(f"Eventos salvos: {caminho_eventos} ({risadas} RISADA, {gritos} GRITO)")


if __name__ == "__main__":
    cli(executar)