"""Passos 6, 20, 27, 33 e 39: corta os clipes com ffmpeg (h264_nvenc com GPU ou
libx264 sem NVENC; áudio com loudnorm) e salva `arquivo` em cortes.json."""

import subprocess
from pathlib import Path

from clipador.audio import faixas_a_usar
from clipador.util import _args_codec, cli, duracao, ler_json, salvar_json


def cortar_um(video: Path, pasta: Path, corte: dict) -> None:
    """Passo 20: corta um único clipe. Valida `0 <= inicio < fim <= duracao`
    do vídeo e grava o caminho do clipe em `corte["arquivo"]`."""
    duracao_total = duracao(video)
    inicio, fim = corte["inicio"], corte["fim"]
    if not 0 <= inicio < fim <= duracao_total:
        raise ValueError(
            f"Corte {corte['id']}: tempos inválidos "
            f"(início={inicio}, fim={fim}, duração do vídeo={duracao_total:.2f}s)."
        )
    duracao_corte = fim - inicio
    pasta_clipes = pasta / "clipes"
    pasta_clipes.mkdir(parents=True, exist_ok=True)
    nome = f"corte_{corte['id']:03d}.mp4"
    destino = pasta_clipes / nome
    # Passo 27: renderiza em .tmp.mp4; só troca para o nome final quando o
    # FFmpeg terminar sem erro e o arquivo tiver mais de 0 bytes — assim um
    # Ctrl+C não deixa .mp4 final pela metade.
    tmp = destino.with_name(destino.stem + ".tmp" + destino.suffix)
    faixas = faixas_a_usar(video)
    args = [
        "ffmpeg", "-y",
        "-ss", str(inicio),
        "-i", str(video),
        "-t", str(duracao_corte),
        "-map", "0:v:0",
    ]
    if len(faixas) == 1:
        # Passo 33: comportamento antigo, uma faixa só.
        # Passo 64: `aresample=async=1:first_pts=0` ANTES do loudnorm —
        # reconstrói a timeline do áudio para buracos na gravação da live não
        # deixarem som e legenda adiantados.
        args += ["-map", f"0:a:{faixas[0]}",
                 "-af", "aresample=async=1:first_pts=0,"
                        "loudnorm=I=-14:TP=-1.5:LRA=11"]
    else:
        # Passo 33: mistura as faixas sem normalização e aplica loudnorm depois.
        entradas = "".join(f"[0:a:{i}]" for i in faixas)
        filtro = (f"{entradas}amix=inputs={len(faixas)}:normalize=0,"
                  f"aresample=async=1:first_pts=0,"
                  f"loudnorm=I=-14:TP=-1.5:LRA=11[a]")
        args += ["-filter_complex", filtro, "-map", "[a]"]
    # Passo 64: taxa de quadros constante na saída (VOD de live pode vir VFR).
    args += ["-fps_mode", "cfr"] + _args_codec() + [
        "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
        str(tmp),
    ]
    subprocess.run(args, check=True)
    if tmp.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg terminou sem erro, mas {tmp.name} está vazio.")
    tmp.replace(destino)
    corte["arquivo"] = str(destino)
    print(f"Corte {corte['id']} pronto: {destino}")


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")

    for corte in cortes:
        if corte["status"] == "descartado":
            continue
        cortar_um(video, pasta, corte)

    salvar_json(pasta / "cortes.json", cortes)


if __name__ == "__main__":
    cli(executar)
