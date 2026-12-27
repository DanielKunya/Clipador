"""Passos 11, 19 e 27: legendas ASS e vídeo vertical 1080x1920 dos cortes aprovados."""

import subprocess
from pathlib import Path

import pysubs2

from clipador.util import cli, ler_json

FILTRO_VERTICAL = (
    "[0:v]split[a][b];"
    "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[bg];"
    "[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
    "[bg][fg]overlay=(W-w)/2:(H-h)/2,subtitles=legenda.ass[v]"
)

CABECALHO_ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Padrao,Arial,80,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,4,0,2,60,60,350,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

PALAVRAS_POR_LINHA = 4


def _ms(segundos: float) -> int:
    """Segundos em milissegundos inteiros (formato que o pysubs2 espera)."""
    return int(round(segundos * 1000))


def _criar_ass(transcricao: dict, corte: dict, pasta: Path) -> Path:
    """ASS com grupos de 4 palavras, tempos relativizados ao inicio do corte."""
    palavras = []
    for seg in transcricao["segmentos"]:
        for p in seg.get("palavras", []):
            if p["inicio"] >= corte["inicio"] and p["fim"] <= corte["fim"] + 0.01:
                palavras.append((max(0.0, p["inicio"] - corte["inicio"]),
                                 max(0.0, p["fim"] - corte["inicio"]),
                                 p["palavra"].strip()))
    palavras.sort(key=lambda p: p[0])

    subs = pysubs2.SSAFile()
    subs.info["PlayResX"] = "1080"
    subs.info["PlayResY"] = "1920"
    estilo = pysubs2.SSAStyle(fontname="Arial", fontsize=80, outline=4,
                              alignment=2, marginv=350)
    subs.styles["Padrao"] = estilo

    for i in range(0, len(palavras), PALAVRAS_POR_LINHA):
        grupo = palavras[i:i + PALAVRAS_POR_LINHA]
        inicio = _ms(grupo[0][0])
        fim = _ms(grupo[-1][1])
        texto = " ".join(p[2] for p in grupo).replace("\n", "\\N")
        subs.append(pysubs2.SSAEvent(start=inicio, end=fim, style="Padrao", text=texto))

    caminho = pasta / "legenda.ass"
    subs.save(str(caminho), format_="ass")
    return caminho


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")
    transcricao = ler_json(pasta / "transcricao.json")
    pasta_verticais = pasta / "verticais"
    pasta_verticais.mkdir(parents=True, exist_ok=True)

    for corte in cortes:
        if corte["status"] != "aprovado":
            continue
        # Passo 19: arquivo nulo ou ausente avisa o id e pula, sem quebrar.
        arquivo = corte.get("arquivo")
        if not arquivo or not Path(arquivo).exists():
            print(f"AVISO: corte {corte['id']} sem clipe, pulando.")
            continue
        arquivo = Path(arquivo)

        _criar_ass(transcricao, corte, pasta)
        destino = pasta_verticais / f"corte_{corte['id']:03d}.mp4"
        # Passo 27: renderiza em .tmp.mp4; só troca para o nome final quando o
        # FFmpeg terminar sem erro e o arquivo tiver mais de 0 bytes — assim um
        # Ctrl+C não deixa .mp4 final pela metade.
        tmp = destino.with_name(destino.stem + ".tmp" + destino.suffix)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(arquivo.resolve()),
                "-filter_complex", FILTRO_VERTICAL,
                "-map", "[v]", "-map", "0:a",
                "-c:v", "h264_nvenc", "-cq", "23", "-pix_fmt", "yuv420p",
                "-c:a", "copy",
                str(tmp.resolve()),
            ],
            check=True,
            cwd=pasta,  # filtro usa só "legenda.ass"
        )
        if tmp.stat().st_size == 0:
            raise RuntimeError(f"FFmpeg terminou sem erro, mas {tmp.name} está vazio.")
        tmp.replace(destino)
        print(f"Vertical do corte {corte['id']}: {destino}")


if __name__ == "__main__":
    cli(executar)