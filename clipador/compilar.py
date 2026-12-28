"""Passos 12, 19 e 27: junta os cortes aprovados em compilado.mp4."""

import subprocess
from pathlib import Path

from clipador.util import cli, ler_json, salvar_json

FILTRO_UNICO = ("scale=1920:1080:force_original_aspect_ratio=decrease,"
                "pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,setsar=1")


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")
    # Passo 19: aprovados com arquivo nulo ou ausente avisam o id e pulam.
    aprovados = []
    for c in cortes:
        if c["status"] != "aprovado":
            continue
        arquivo = c.get("arquivo")
        if not arquivo or not Path(arquivo).exists():
            print(f"AVISO: corte {c['id']} sem clipe, pulando.")
            continue
        aprovados.append(c)
    aprovados.sort(key=lambda c: c["inicio"])
    if not aprovados:
        print("Nenhum corte aprovado; nada para compilar.")
        return

    pasta_unificados = pasta / "unificados"
    pasta_unificados.mkdir(parents=True, exist_ok=True)

    # 1. Recodifica todos para o mesmo formato.
    # Passo 47: as partes viram .mkv com áudio PCM — juntar partes em AAC com
    # `-c copy` acumula um pequeno atraso a cada corte (medido: 0,08 s em 10
    # cortes); o áudio é recodificado só na junção final.
    nomes = []
    for corte in aprovados:
        origem = Path(corte["arquivo"])
        destino = pasta_unificados / f"parte_{corte['id']:03d}.mkv"
        # Passo 27: renderiza em .tmp.mkv; só troca para o nome final quando o
        # FFmpeg terminar sem erro e o arquivo tiver mais de 0 bytes — assim um
        # Ctrl+C não deixa final pela metade.
        tmp = destino.with_name(destino.stem + ".tmp" + destino.suffix)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(origem),
                "-vf", FILTRO_UNICO,
                "-c:v", "h264_nvenc", "-cq", "23", "-pix_fmt", "yuv420p",
                "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
                str(tmp),
            ],
            check=True,
        )
        if tmp.stat().st_size == 0:
            raise RuntimeError(f"FFmpeg terminou sem erro, mas {tmp.name} está vazio.")
        tmp.replace(destino)
        nomes.append(destino.name)
        print(f"Unificado: {destino}")

    # 2. Junção: vídeo sem recodificar; áudio PCM vira AAC uma única vez.
    lista = pasta_unificados / "lista.txt"
    with open(lista, "w", encoding="utf-8") as arq:
        for nome in nomes:
            arq.write(f"file '{nome}'\n")

    compilado = pasta / "compilado.mp4"
    # Passo 27: igual acima — .tmp.mp4 até o FFmpeg terminar sem erro.
    tmp = compilado.with_name(compilado.stem + ".tmp" + compilado.suffix)
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lista),
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(tmp)],
        check=True,
    )
    if tmp.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg terminou sem erro, mas {tmp.name} está vazio.")
    tmp.replace(compilado)
    print(f"Compilado: {compilado}")


if __name__ == "__main__":
    cli(executar)