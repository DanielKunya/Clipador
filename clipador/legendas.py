"""Passos 11, 19, 27, 36 e 56: legendas ASS e vídeo vertical 1080x1920 dos
cortes aprovados."""

import subprocess
from pathlib import Path

import pysubs2

import config
from clipador.util import _args_codec, cli, ler_json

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

# Passo 36: a palavra falada fica em amarelo e as demais em branco. Cores no
# formato ASS &HBBGGRR& (amarelo = B0 G255 R255).
COR_AMARELO = "{\\c&H00FFFF&}"
COR_BRANCO = "{\\c&H00FFFFFF&}"


def _ms(segundos: float) -> int:
    """Segundos em milissegundos inteiros (formato que o pysubs2 espera)."""
    return int(round(segundos * 1000))


def _agrupar(palavras: list) -> list[list]:
    """Passo 36: agrupa palavras para a legenda. Novo grupo quando a pausa
    entre uma palavra e a seguinte passa de `config.PAUSA_LEGENDA` segundos ou
    quando o grupo já juntou `PALAVRAS_POR_LINHA` palavras. Passo 46: também
    abre grupo novo quando a próxima palavra faria a linha passar de
    `config.LETRAS_POR_LINHA` caracteres."""
    grupos = []
    grupo = []

    def _passa_limite(proxima) -> bool:
        atual = len(" ".join(p[2] for p in grupo))
        return atual + 1 + len(proxima[2]) > config.LETRAS_POR_LINHA

    for palavra in palavras:
        if grupo and (palavra[0] - grupo[-1][1] > config.PAUSA_LEGENDA
                      or len(grupo) >= PALAVRAS_POR_LINHA
                      or _passa_limite(palavra)):
            grupos.append(grupo)
            grupo = []
        grupo.append(palavra)
    if grupo:
        grupos.append(grupo)
    return grupos


def _criar_ass(transcricao: dict, corte: dict, pasta: Path) -> Path:
    """Passo 36: ASS com destaque palavra a palavra — um evento por palavra,
    com a palavra falada em amarelo e as demais em branco. Grupos de no máximo
    PALAVRAS_POR_LINHA palavras, quebrando na pausa maior que PAUSA_LEGENDA.
    Tempos relativizados ao inicio do corte."""
    palavras = []
    for seg in transcricao["segmentos"]:
        for p in seg.get("palavras", []):
            if p["inicio"] >= corte["inicio"] and p["fim"] <= corte["fim"] + 0.01:
                # Passo 46: cada palavra em maiúsculas (nunca o texto com as
                # tags de cor, que é montado mais abaixo).
                palavras.append((max(0.0, p["inicio"] - corte["inicio"]),
                                 max(0.0, p["fim"] - corte["inicio"]),
                                 p["palavra"].strip().upper()))
    palavras.sort(key=lambda p: p[0])

    subs = pysubs2.SSAFile()
    subs.info["PlayResX"] = "1080"
    subs.info["PlayResY"] = "1920"
    estilo = pysubs2.SSAStyle(fontname="Arial", fontsize=80, outline=4,
                              alignment=2, marginv=350)
    subs.styles["Padrao"] = estilo

    for grupo in _agrupar(palavras):
        for j, atual in enumerate(grupo):
            # A palavra atual fica amarela do seu inicio até a próxima começar
            # (ou até o seu próprio fim, na última palavra do grupo).
            inicio = _ms(atual[0])
            fim = _ms(grupo[j + 1][0] if j + 1 < len(grupo) else atual[1])
            partes = []
            for k, p in enumerate(grupo):
                if k == j:
                    partes.append(COR_AMARELO + p[2] + COR_BRANCO)
                else:
                    partes.append(p[2])
            texto = " ".join(partes).replace("\n", "\\N")
            subs.append(pysubs2.SSAEvent(start=inicio, end=fim, style="Padrao",
                                         text=texto))

    caminho = pasta / "legenda.ass"
    subs.save(str(caminho), format_="ass")
    return caminho


def gerar_uma(arquivo: Path, corte: dict, transcricao: dict,
              pasta: Path, destino: Path) -> Path:
    """Passo 74: renderiza UM corte como vertical 9:16 com legenda — o mesmo
    passo 27 de `executar`, extraído para o servidor poder chamar clipe a clipe
    durante o Exportar. `pasta` é o diretório de trabalho (o filtro usa só
    "legenda.ass", gravado ali); `destino` o arquivo final. Devolve o caminho
    do vertical pronto."""
    _criar_ass(transcricao, corte, pasta)
    # Passo 27: renderiza em .tmp.mp4; só troca para o nome final quando o
    # FFmpeg terminar sem erro e o arquivo tiver mais de 0 bytes — assim um
    # Ctrl+C não deixa .mp4 final pela metade.
    tmp = destino.with_name(destino.stem + ".tmp" + destino.suffix)
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(arquivo.resolve()),
            "-filter_complex", FILTRO_VERTICAL,
            "-map", "[v]", "-map", "0:a",
            *_args_codec(),
            "-c:a", "copy",
            str(tmp.resolve()),
        ],
        check=True,
        cwd=pasta,  # filtro usa só "legenda.ass"
    )
    if tmp.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg terminou sem erro, mas {tmp.name} está vazio.")
    tmp.replace(destino)
    return destino


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")
    transcricao = ler_json(pasta / "transcricao.json")
    pasta_verticais = pasta / "verticais"
    pasta_verticais.mkdir(parents=True, exist_ok=True)
    # Passo 56: apaga os verticais de execuções anteriores — um corte que não
    # está mais aprovado (ou não existe mais) não pode continuar na pasta.
    for antigo in pasta_verticais.glob("corte_*.mp4"):
        antigo.unlink()

    for corte in cortes:
        if corte["status"] != "aprovado":
            continue
        # Passo 19: arquivo nulo ou ausente avisa o id e pula, sem quebrar.
        arquivo = corte.get("arquivo")
        if not arquivo or not Path(arquivo).exists():
            print(f"AVISO: corte {corte['id']} sem clipe, pulando.")
            continue
        arquivo = Path(arquivo)

        # Passo 74: a renderização de um corte saiu para `gerar_uma` (o
        # servidor usa a mesma função no Exportar).
        destino = gerar_uma(arquivo, corte, transcricao, pasta,
                            pasta_verticais / f"corte_{corte['id']:03d}.mp4")
        print(f"Vertical do corte {corte['id']}: {destino}")


if __name__ == "__main__":
    cli(executar)