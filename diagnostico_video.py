"""Passo 64: diagnóstico de um vídeo de live — mostra, via ffprobe, o que o
arquivo tem de fato em cada faixa (vídeo e áudio): codec, `start_time`,
duração, `r_frame_rate` e `avg_frame_rate`.

Uso: `python diagnostico_video.py <video>`

Serve para caçar dessincronia de áudio em VODs com buracos na gravação:
`start_time` estranho, durações diferentes entre as faixas e
`avg_frame_rate` diferente de `r_frame_rate` são os sinais típicos.
"""

import json
import subprocess
import sys


def coletar_streams(video: str) -> list[dict]:
    """Roda o ffprobe e devolve a lista de faixas do arquivo."""
    resultado = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_streams",
            "-of", "json",
            str(video),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    resultado.check_returncode()
    return json.loads(resultado.stdout).get("streams", [])


def _campo(stream: dict, nome: str) -> str:
    valor = stream.get(nome)
    return "-" if valor in (None, "N/A") else str(valor)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"Uso: python {argv[0]} <video>")
        return 2
    video = argv[1]
    try:
        streams = coletar_streams(video)
    except FileNotFoundError:
        print("ffprobe não encontrado — instale o FFmpeg.")
        return 1
    except subprocess.CalledProcessError as erro:
        print(f"ffprobe falhou para {video}: {erro.stderr or erro}")
        return 1

    print(f"Faixas em {video}:")
    for stream in streams:
        print(f"  faixa {stream.get('index', '?')} "
              f"({stream.get('codec_type', '?')}):")
        print(f"    codec:          {_campo(stream, 'codec_name')}")
        print(f"    start_time:     {_campo(stream, 'start_time')}")
        print(f"    duration:       {_campo(stream, 'duration')}")
        print(f"    r_frame_rate:   {_campo(stream, 'r_frame_rate')}")
        print(f"    avg_frame_rate: {_campo(stream, 'avg_frame_rate')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))