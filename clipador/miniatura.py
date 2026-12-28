"""Passos 10, 44 e 56: miniatura por corte — o quadro mais nítido com o
título escrito."""

import subprocess
from pathlib import Path

import numpy as np

from clipador.util import cli, ler_json

FONTE = "C:/Windows/Fonts/impact.ttf"
LARGURA, ALTURA = 1280, 720
BRILHO_MINIMO = 40


def _extrair_quadros(video: Path, pasta: Path, corte: dict) -> list[Path]:
    """Extrai 10 quadros espaçados entre inicio e fim como PNGs temporários."""
    pasta_quadros = pasta / "quadros"
    pasta_quadros.mkdir(parents=True, exist_ok=True)
    inicio, fim = corte["inicio"], corte["fim"]
    passos = 10
    quadros = []
    for i in range(passos):
        t = inicio + (fim - inicio) * i / passos
        destino = pasta_quadros / f"q_{corte['id']:03d}_{i:02d}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(t), "-i", str(video),
             "-frames:v", "1", str(destino)],
            check=True, capture_output=True,
        )
        if destino.exists():
            quadros.append(destino)
    return quadros


def _brilho(caminho: Path) -> float:
    import cv2
    bgr = cv2.imdecode(np.fromfile(caminho, np.uint8), cv2.IMREAD_COLOR)
    return float(bgr.mean())


def _nitidez(caminho: Path) -> float:
    """Variância do Laplaciano em cinza; maior = mais nítido."""
    import cv2
    bgr = cv2.imdecode(np.fromfile(caminho, np.uint8), cv2.IMREAD_COLOR)
    cinza = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(cinza, cv2.CV_64F).var())


def gerar_uma(video: Path, pasta: Path, corte: dict) -> None:
    """Passo 44: gera a miniatura de um único corte (usada pelo `executar` e
    pelo botão "Refazer clipe" da revisão). Não levanta erro por corte: se
    faltar quadro, apenas avisa."""
    destino = pasta / "clipes" / f"corte_{corte['id']:03d}.jpg"
    destino.parent.mkdir(parents=True, exist_ok=True)

    quadros = _extrair_quadros(video, pasta, corte)
    if not quadros:
        print(f"AVISO: corte {corte['id']} sem quadros.")
        return

    brilhantes = [q for q in quadros if _brilho(q) >= BRILHO_MINIMO]
    if brilhantes:
        melhor = max(brilhantes, key=_nitidez)
    else:
        melhor = quadros[len(quadros) // 2]  # todos escuros: usa o do meio

    # Pillow: redimensiona sem distorcer e escreve o título em até 2 linhas.
    import cv2
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    bgr = cv2.imdecode(np.fromfile(melhor, np.uint8), cv2.IMREAD_COLOR)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    img = Image.fromarray(rgb)
    img = ImageOps.fit(img, (LARGURA, ALTURA), method=Image.LANCZOS)

    titulo = (corte.get("titulo") or "").strip()
    if titulo:
        # Passo 56: se a fonte não existir (fora do Windows), cai para a
        # fonte padrão do Pillow em vez de parar o corte.
        if Path(FONTE).exists():
            fonte = ImageFont.truetype(FONTE, 64)
        else:
            fonte = ImageFont.load_default(64)
        # Quebra em até 2 linhas na palavra mais próxima do meio.
        palavras = titulo.split()
        linhas = [titulo]
        if len(palavras) > 1:
            meio = len(titulo) // 2
            i_melhor = min(range(len(palavras)),
                           key=lambda i: abs(sum(len(p) + 1 for p in palavras[:i]) - meio))
            linhas = [" ".join(palavras[:i_melhor + 1]), " ".join(palavras[i_melhor + 1:])]

        desenho = ImageDraw.Draw(img)
        altura_linha = 76
        y = ALTURA - altura_linha * len(linhas) - 40
        for linha in linhas:
            bbox = desenho.textbbox((0, 0), linha, font=fonte)
            x = (LARGURA - (bbox[2] - bbox[0])) // 2
            desenho.text((x, y), linha, font=fonte, fill="white",
                         stroke_width=6, stroke_fill="black")
            y += altura_linha

    img.save(destino, "JPEG", quality=92)
    print(f"Miniatura do corte {corte['id']}: {destino}")

    # Limpa os quadros temporários deste corte.
    for q in quadros:
        q.unlink(missing_ok=True)


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")

    for corte in cortes:
        if corte["status"] == "descartado":
            continue
        # Passo 56: um corte com problema (quadro corrompido, erro do FFmpeg)
        # não pode parar a miniatura dos outros — avisa e segue.
        try:
            gerar_uma(video, pasta, corte)
        except Exception as exc:
            print(f"AVISO: corte {corte.get('id')} sem miniatura: {exc}")


if __name__ == "__main__":
    cli(executar)