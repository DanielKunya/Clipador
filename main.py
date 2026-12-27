"""Passos 6, 9, 10, 13, 16, 17, 25 e 26: roda as etapas de um vídeo (ou de uma pasta
inteira) e retoma de onde parou usando `progresso.json`."""

import logging
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from clipador.util import (
    ler_json,
    ler_progresso,
    limpar_progresso,
    marcar_progresso,
    pasta_do_video,
    salvar_json,
)

ETAPAS = ["audio", "transcrever", "eventos", "notas", "reavaliar", "selecionar",
          "cortar", "textos", "miniatura"]
# Passo 16: arquivo de cache de cada etapa; `--refazer` apaga antes de refazer.
CACHES = {
    "audio": "audio.wav",
    "transcrever": "transcricao.json",
    "eventos": "eventos.json",
}
EXTENSOES = {".mp4", ".mkv", ".mov"}


def _herdar_status(pasta: Path) -> None:
    """Passos 16 e 26: herda o trabalho feito nos cortes antigos.

    Corte novo que se sobrepõe em mais de 50% a um corte antigo aprovado ou
    descartado herda `status`, `avaliado_em` e `ajustado_manualmente`; se o
    antigo foi ajustado na mão, herda também `inicio` e `fim`. Corte antigo
    aprovado sem equivalente novo continua na lista. No fim os `id` são
    renumerados por ordem de `inicio`."""
    anteriores = ler_json(pasta / "cortes_anterior.json")
    novos = ler_json(pasta / "cortes.json")
    casados = set()  # índices de anteriores que casaram com algum novo
    for novo in novos:
        duracao_novo = novo["fim"] - novo["inicio"]
        if duracao_novo <= 0:
            continue
        for i, velho in enumerate(anteriores):
            if velho["status"] not in ("aprovado", "descartado"):
                continue
            sobre = max(0.0, min(novo["fim"], velho["fim"])
                        - max(novo["inicio"], velho["inicio"]))
            if sobre / duracao_novo > 0.5:
                casados.add(i)
                novo["status"] = velho["status"]
                # Passo 26: herda quando foi avaliado e, se mexeram na mão,
                # herda os tempos ajustados também.
                if "avaliado_em" in velho:
                    novo["avaliado_em"] = velho["avaliado_em"]
                novo["ajustado_manualmente"] = bool(velho.get("ajustado_manualmente", False))
                if velho.get("ajustado_manualmente"):
                    novo["inicio"] = velho["inicio"]
                    novo["fim"] = velho["fim"]
                break
    # Passo 26: corte antigo aprovado sem equivalente novo continua na lista.
    for i, velho in enumerate(anteriores):
        if i not in casados and velho["status"] == "aprovado":
            novos.append(dict(velho))
    # Passo 26: renumera os id por ordem de inicio.
    novos.sort(key=lambda c: c["inicio"])
    for numero, corte in enumerate(novos, start=1):
        corte["id"] = numero
    salvar_json(pasta / "cortes.json", novos)


def _rodar_etapa(etapa: str, video: Path) -> None:
    """Passo 17: roda a etapa capturando stderr com utf-8; se falhar, mostra no
    terminal e grava em `saida/log.txt` o nome da etapa e as últimas 30 linhas
    do erro (vale para pasta inteira e para vídeo único)."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        subprocess.run(
            [sys.executable, "-m", f"clipador.{etapa}", str(video)],
            check=True,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    except subprocess.CalledProcessError as erro:
        ultimas = (erro.stderr or "").splitlines()[-30:]
        texto = "\n".join(ultimas)
        print(f"ERRO na etapa {etapa} de {video.name}:")
        if texto:
            print(texto)
        logging.error("etapa %s falhou em %s:\n%s", etapa, video, texto)
        raise


def processar_video(video: Path, refazer: str | None = None) -> None:
    pasta = pasta_do_video(video)
    progresso = ler_progresso(pasta)

    inicio = 0
    if refazer is not None:
        # Passo 16: refaz esta etapa e TODAS as seguintes.
        pendentes = ETAPAS[ETAPAS.index(refazer):]
        for etapa in pendentes:
            cache = CACHES.get(etapa)
            if cache and (pasta / cache).exists():
                (pasta / cache).unlink()
        limpar_progresso(pasta, pendentes)
        for etapa in pendentes:
            progresso.pop(etapa, None)
        inicio = ETAPAS.index(refazer)

    # Passo 25: se alguma etapa vai rodar, apaga concluido.txt antes de começar —
    # assim uma falha no meio do caminho não deixa o vídeo marcado como concluído.
    if any(progresso.get(etapa) != "concluido" for etapa in ETAPAS[inicio:]):
        caminho_concluido = pasta / "concluido.txt"
        if caminho_concluido.exists():
            caminho_concluido.unlink()

    for etapa in ETAPAS[inicio:]:
        if progresso.get(etapa) == "concluido":
            print(f"pulo {etapa} (progresso.json marca como concluido)")
            continue
        print(f"=== {etapa} ===")
        if etapa == "selecionar" and (pasta / "cortes.json").exists():
            # Passo 16: guarda os cortes antigos para herdar aprovações.
            shutil.copy2(pasta / "cortes.json", pasta / "cortes_anterior.json")
            # Passo 26: backup com data para não perder histórico entre refações.
            carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
            shutil.copy2(pasta / "cortes.json", pasta / f"cortes_{carimbo}.json")
        _rodar_etapa(etapa, video)
        if etapa == "selecionar" and (pasta / "cortes_anterior.json").exists():
            _herdar_status(pasta)
        marcar_progresso(pasta, etapa)
        progresso[etapa] = "concluido"

    (pasta / "concluido.txt").write_text("ok", encoding="utf-8")


def main() -> None:
    args = sys.argv[1:]
    refazer = None
    if "--refazer" in args:
        pos = args.index("--refazer")
        if pos + 1 >= len(args):
            print("Uso: --refazer exige o nome de uma etapa")
            sys.exit(1)
        refazer = args[pos + 1]
        args = args[:pos] + args[pos + 2:]
    if not args:
        print("Uso: python main.py <video ou pasta> [--refazer ETAPA]")
        sys.exit(1)
    if refazer is not None and refazer not in ETAPAS:
        print(f"Etapa desconhecida: {refazer}. Opções: {', '.join(ETAPAS)}")
        sys.exit(1)
    alvo = Path(args[0])
    if not alvo.exists():
        print(f"Caminho não encontrado: {alvo}")
        sys.exit(1)

    # Passo 13: logging em saida/log.txt para não perder erros.
    # Passo 17: utf-8 para os acentos dos erros ficarem legíveis.
    Path("saida").mkdir(exist_ok=True)
    logging.basicConfig(
        filename="saida/log.txt",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )

    if alvo.is_dir():
        videos = sorted(v for v in alvo.iterdir() if v.suffix.lower() in EXTENSOES)
        if not videos:
            print(f"Nenhum vídeo em {alvo}")
            sys.exit(1)
        # Passo 25: conta concluídos, pulados e com erro para o resumo do fim.
        concluidos, pulados, com_erro = [], [], []
        for video in videos:
            pasta = pasta_do_video(video)
            # Sem --refazer, vídeo concluído é pulado; com --refazer, refaz mesmo.
            if refazer is None and (pasta / "concluido.txt").exists():
                print(f"pulo {video.name} (concluido.txt existe)")
                logging.info("pulado: %s (concluido.txt existe)", video)
                pulados.append(video.name)
                continue
            try:
                processar_video(video, refazer)
                concluidos.append(video.name)
            except Exception as erro:
                # Um erro não pode parar os outros.
                print(f"ERRO em {video.name}: {erro}")
                logging.exception("erro ao processar %s", video)
                com_erro.append(video.name)
        # Passo 25: resumo do lote.
        print(f"Resumo do lote: {len(concluidos)} concluído(s), "
              f"{len(pulados)} pulado(s), {len(com_erro)} com erro")
        if com_erro:
            print("Com erro: " + ", ".join(com_erro))
    else:
        processar_video(alvo, refazer)


if __name__ == "__main__":
    main()