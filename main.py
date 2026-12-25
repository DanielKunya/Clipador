"""Passos 6, 9, 10 e 13: roda as etapas de um vídeo (ou de uma pasta inteira)."""

import logging
import subprocess
import sys
from pathlib import Path

from clipador.util import pasta_do_video

ETAPAS = ["audio", "transcrever", "eventos", "notas", "selecionar", "cortar",
          "textos", "miniatura"]
EXTENSOES = {".mp4", ".mkv", ".mov"}


def processar_video(video: Path) -> None:
    pasta = pasta_do_video(video)
    for etapa in ETAPAS:
        # Se cortes.json já existir, pula selecionar para não apagar aprovações.
        if etapa == "selecionar" and (pasta / "cortes.json").exists():
            print(f"pulo {etapa} (cortes.json já existe)")
            continue
        print(f"=== {etapa} ===")
        subprocess.run([sys.executable, "-m", f"clipador.{etapa}", str(video)], check=True)
    (pasta / "concluido.txt").write_text("ok", encoding="utf-8")


def main() -> None:
    if len(sys.argv) < 2:
        print("Uso: python main.py <video ou pasta>")
        sys.exit(1)
    alvo = Path(sys.argv[1])
    if not alvo.exists():
        print(f"Caminho não encontrado: {alvo}")
        sys.exit(1)

    # Passo 13: logging em saida/log.txt para não perder erros.
    Path("saida").mkdir(exist_ok=True)
    logging.basicConfig(
        filename="saida/log.txt",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    if alvo.is_dir():
        videos = sorted(v for v in alvo.iterdir() if v.suffix.lower() in EXTENSOES)
        if not videos:
            print(f"Nenhum vídeo em {alvo}")
            sys.exit(1)
        for video in videos:
            pasta = pasta_do_video(video)
            if (pasta / "concluido.txt").exists():
                print(f"pulo {video.name} (concluido.txt existe)")
                logging.info("pulado: %s (concluido.txt existe)", video)
                continue
            try:
                processar_video(video)
            except Exception as erro:
                # Um erro não pode parar os outros.
                print(f"ERRO em {video.name}: {erro}")
                logging.exception("erro ao processar %s", video)
    else:
        processar_video(alvo)


if __name__ == "__main__":
    main()