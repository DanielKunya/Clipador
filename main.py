"""Passos 6, 9, 10, 13, 16, 17, 25, 26, 40, 48, 52, 55, 56 e 65: roda as etapas
de um vídeo (ou de uma pasta inteira) e retoma de onde parou usando
`progresso.json`."""

import logging
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from clipador.transcrever import _avisar_config_mudou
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
    # Passo 76: as notas parciais são apagadas no `--refazer notas` para que
    # todos os blocos sejam refeitos (o candidatos.json é reescrito de todo modo).
    "notas": "notas_parciais.json",
}
EXTENSOES = {".mp4", ".mkv", ".mov"}
# Passo 48: etapas que usam a IA (Ollama). Se falta alguma delas, o Ollama é
# conferido antes de começar — não vale a pena transcrever por muito tempo
# para só depois descobrir que o Ollama está fechado.
ETAPAS_IA = ["notas", "reavaliar", "textos"]


def _precisa_ollama(pasta: Path, refazer: str | None) -> bool:
    """Passo 48: True se falta alguma etapa de IA para este vídeo ou se o
    `--refazer` força refazê-las (refazer uma etapa até `textos` refaz todas as
    etapas seguintes, incluindo as de IA)."""
    if refazer is not None and ETAPAS.index(refazer) <= ETAPAS.index("textos"):
        return True
    progresso = ler_progresso(pasta)
    return any(progresso.get(etapa) != "concluido" for etapa in ETAPAS_IA)


def _checar_ollama_ou_saia() -> None:
    """Passo 48: chama `checar_ollama()` e `checar_modelo()`; se algum der
    FALHA, mostra como corrigir e sai com código 1 sem processar nada."""
    from diagnostico import FALHA, checar_modelo, checar_ollama
    nivel, texto = checar_ollama()
    if nivel == FALHA:
        print(f"FALHA: {texto}")
        print("Abra o Ollama e tente de novo.")
        sys.exit(1)
    nivel, texto = checar_modelo()
    if nivel == FALHA:
        print(f"FALHA: {texto}")
        print("Rode o `ollama pull` indicado acima e tente de novo.")
        sys.exit(1)


def _sobreposicao(a: dict, b: dict) -> float:
    """Segundos de sobreposição entre dois cortes."""
    return max(0.0, min(a["fim"], b["fim"]) - max(a["inicio"], b["inicio"]))


def _herdar_status(pasta: Path) -> None:
    """Passos 16, 26 e 52: herda o trabalho feito nos cortes antigos.

    Corte novo que se sobrepõe em mais de 50% a um corte antigo aprovado ou
    descartado herda `status`, `avaliado_em` e `ajustado_manualmente`; se o
    antigo foi ajustado na mão, herda também `inicio` e `fim`; ainda herda
    `categoria`, `motivo_descarte`, `motivo_texto`, `inicio_ia` e `fim_ia` e,
    se o antigo teve textos editados, herda `titulo`, `descricao`, `tags` e
    `textos_editados`. Antigos manuais NÃO entram no casamento e são sempre
    copiados; corte novo que se sobrepõe em mais de 50% a um manual aprovado
    é removido. Corte antigo aprovado sem equivalente novo continua na lista.
    No fim os `id` são renumerados por ordem de `inicio`."""
    anteriores = ler_json(pasta / "cortes_anterior.json")
    novos = ler_json(pasta / "cortes.json")
    # Passo 52: manuais não casam com novos e sempre sobrevivem.
    manuais = [v for v in anteriores if v.get("origem") == "manual"]
    manuais_aprovados = [v for v in manuais if v["status"] == "aprovado"]
    casados = set()  # índices de anteriores que casaram com algum novo
    final = []
    for novo in novos:
        duracao_novo = novo["fim"] - novo["inicio"]
        if duracao_novo <= 0:
            final.append(novo)
            continue
        # Passo 52: corte novo que se sobrepõe em mais de 50% a um manual
        # aprovado é removido — o trabalho manual nunca é perdido.
        if any(_sobreposicao(novo, m) / duracao_novo > 0.5
               for m in manuais_aprovados):
            continue
        for i, velho in enumerate(anteriores):
            # Passo 52: manuais não entram no casamento.
            if velho.get("origem") == "manual":
                continue
            if velho["status"] not in ("aprovado", "descartado"):
                continue
            if _sobreposicao(novo, velho) / duracao_novo > 0.5:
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
                # Passo 52/77: herda categoria, motivo (do usuário e os
                # campos antigos), marcas e os tempos originais da IA.
                for campo in ("categoria", "motivo_descarte", "motivo_texto",
                              "motivo_usuario", "marcas",
                              "inicio_ia", "fim_ia"):
                    if campo in velho:
                        novo[campo] = velho[campo]
                # Passo 52: textos que foram editados na mão também.
                if velho.get("textos_editados"):
                    for campo in ("titulo", "descricao", "tags", "textos_editados"):
                        if campo in velho:
                            novo[campo] = velho[campo]
                break
        final.append(novo)
    # Passo 26: corte antigo aprovado sem equivalente novo continua na lista.
    # Os manuais ficam de fora: eles são copiados no laço abaixo, sempre.
    for i, velho in enumerate(anteriores):
        if i not in casados and velho["status"] == "aprovado":
            if velho.get("origem") == "manual":
                continue
            final.append(dict(velho))
    # Passo 52: os manuais são SEMPRE copiados, avaliado ou não.
    for velho in manuais:
        final.append(dict(velho))
    # Passo 26: renumera os id por ordem de inicio.
    final.sort(key=lambda c: c["inicio"])
    for numero, corte in enumerate(final, start=1):
        corte["id"] = numero
    salvar_json(pasta / "cortes.json", final)


def _contar_cortes(pasta: Path) -> int:
    """Passo 40: quantos cortes existem em `cortes.json` (0 se ainda não há)."""
    caminho = pasta / "cortes.json"
    if not caminho.exists():
        return 0
    try:
        dados = ler_json(caminho)
    except (OSError, ValueError):
        return 0
    return len(dados) if isinstance(dados, list) else 0


def _limpar_pesados(pasta: Path) -> list[Path]:
    """Passo 40: apaga SOMENTE os arquivos pesados da pasta de saída:
    `audio.wav`, `quadros/` e `unificados/`. JSONs, clipes e o resto ficam."""
    apagados = []
    audio = pasta / "audio.wav"
    if audio.exists():
        audio.unlink()
        apagados.append(audio)
    for nome in ("quadros", "unificados"):
        subpasta = pasta / nome
        if subpasta.is_dir():
            shutil.rmtree(subpasta)
            apagados.append(subpasta)
    return apagados


def _escrever_resumo(caminho: Path, registros: list[dict]) -> None:
    """Passo 40: grava `saida/resumo.txt` no fim do lote — tempo por etapa,
    total de cortes e erros. Cada registro tem `nome`, `status`
    (`concluido`/`pulado`/`erro`), `tempos` ({etapa: segundos}), `cortes` (int)
    e `erro` (texto ou None)."""
    concluidos = [r for r in registros if r["status"] == "concluido"]
    pulados = [r for r in registros if r["status"] == "pulado"]
    com_erro = [r for r in registros if r["status"] == "erro"]
    linhas = [
        f"Resumo do lote — {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}",
        "",
        f"Videos: {len(registros)} | concluidos: {len(concluidos)} | "
        f"pulados: {len(pulados)} | com erro: {len(com_erro)}",
        "",
        "Tempo por etapa (soma de todos os videos):",
    ]
    totais: dict[str, float] = {}
    for registro in registros:
        for etapa, segundos in registro["tempos"].items():
            totais[etapa] = totais.get(etapa, 0.0) + segundos
    if totais:
        for etapa in ETAPAS:
            if etapa in totais:
                linhas.append(f"  {etapa}: {totais[etapa]:.1f}s")
    else:
        linhas.append("  (nenhuma etapa rodou)")
    linhas.append("")
    linhas.append("Por video:")
    for registro in registros:
        detalhe = ", ".join(f"{e}={s:.1f}s" for e, s in registro["tempos"].items())
        if not detalhe:
            detalhe = "sem etapas"
        linhas.append(f"  {registro['nome']} [{registro['status']}]: "
                      f"{registro['cortes']} corte(s) — {detalhe}")
    total_cortes = sum(r["cortes"] for r in registros)
    linhas.append("")
    linhas.append(f"Total de cortes: {total_cortes}")
    linhas.append("")
    linhas.append("Erros:")
    if com_erro:
        for registro in com_erro:
            linhas.append(f"  {registro['nome']}: {registro['erro']}")
    else:
        linhas.append("  (nenhum)")
    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def _rodar_etapa(etapa: str, video: Path) -> None:
    """Passo 17: roda a etapa capturando stderr com utf-8; se falhar, mostra no
    terminal e grava em `saida/log.txt` o nome da etapa e as últimas 30 linhas
    do erro (vale para pasta inteira e para vídeo único).
    Passo 55: usa `Popen` e repassa o stderr ao terminal linha a linha (o que
    antes era jogado fora enquanto a etapa durava); as últimas 30 linhas ficam
    guardadas para o caso de erro."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, "-m", f"clipador.{etapa}", str(video)]
    processo = subprocess.Popen(
        cmd,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    ultimas: list[str] = []
    if processo.stderr is not None:
        for linha in processo.stderr:
            print(linha, end="")
            ultimas.append(linha)
            ultimas = ultimas[-30:]
    codigo = processo.wait()
    if codigo != 0:
        texto = "".join(ultimas)
        print(f"ERRO na etapa {etapa} de {video.name}:")
        logging.error("etapa %s falhou em %s:\n%s", etapa, video, texto)
        erro = subprocess.CalledProcessError(codigo, cmd, stderr=texto)
        # Passo 40: quem captura sabe em qual etapa falhou.
        erro.etapa = etapa
        raise erro


def processar_video(video: Path, refazer: str | None = None) -> dict:
    """Roda as etapas pendentes de um vídeo e devolve as estatísticas do Passo 40:
    `{"tempos": {etapa: segundos}, "cortes": int}`. Se alguma etapa falhar, o
    erro ganha os atributos `etapa` e `tempos_parciais` antes de ser relançado."""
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

    # Passo 56: se a configuração que afeta áudio/transcrição mudou desde a
    # última transcrição, avisa para refazer com `--refazer audio`. Com
    # `--refazer audio` a transcrição já foi apagada acima, então não avisa.
    if (pasta / "transcricao.json").exists():
        _avisar_config_mudou(pasta)

    # Passo 25: se alguma etapa vai rodar, apaga concluido.txt antes de começar —
    # assim uma falha no meio do caminho não deixa o vídeo marcado como concluído.
    if any(progresso.get(etapa) != "concluido" for etapa in ETAPAS[inicio:]):
        caminho_concluido = pasta / "concluido.txt"
        if caminho_concluido.exists():
            caminho_concluido.unlink()

    tempos: dict[str, float] = {}
    try:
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
            # Passo 40: cronometra cada etapa para o resumo do lote.
            t0 = time.monotonic()
            _rodar_etapa(etapa, video)
            tempos[etapa] = time.monotonic() - t0
            if etapa == "selecionar" and (pasta / "cortes_anterior.json").exists():
                _herdar_status(pasta)
            marcar_progresso(pasta, etapa)
            progresso[etapa] = "concluido"
    except Exception as erro:
        # Passo 40: as estatísticas parciais viajam com o erro para o resumo.
        erro.tempos_parciais = tempos
        raise

    (pasta / "concluido.txt").write_text("ok", encoding="utf-8")
    # Passo 40: estatísticas para o `saida/resumo.txt` do fim do lote.
    return {"tempos": tempos, "cortes": _contar_cortes(pasta)}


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
    # Passo 40: `--limpar` apaga só audio.wav, quadros/ e unificados/ e sai.
    limpar = "--limpar" in args
    args = [a for a in args if a != "--limpar"]
    if not args:
        print("Uso: python main.py <video ou pasta> [--refazer ETAPA] [--limpar]")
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

    if limpar:
        # Passo 40: limpeza — apaga só os pesados, não processa nada.
        if alvo.is_dir():
            videos = sorted(v for v in alvo.iterdir() if v.suffix.lower() in EXTENSOES)
            if not videos:
                print(f"Nenhum vídeo em {alvo}")
                sys.exit(1)
            alvos = [pasta_do_video(v) for v in videos]
        else:
            alvos = [pasta_do_video(alvo)]
        total = 0
        for pasta in alvos:
            for caminho in _limpar_pesados(pasta):
                print(f"apagado: {caminho}")
                total += 1
        print(f"Limpeza concluída: {total} item(ns) apagado(s).")
        return

    # Passo 65: samples novos (pasta `samples/`) viram exemplos em
    # `dados/exemplos.json` antes do primeiro vídeo. Import local: `samples`
    # usa ollama/pydantic, e `main` precisa importar sem eles no CI.
    from clipador.samples import ha_samples_novos, processar_samples
    samples_novos = ha_samples_novos()
    if samples_novos:
        print("Samples novos encontrados; processando antes dos vídeos.")

    # Passo 48: confere o Ollama antes da primeira etapa — uma vez só, mesmo em
    # lote; se der FALHA, sai com código 1 sem processar nada.
    if alvo.is_dir():
        pastas = [pasta_do_video(v) for v in sorted(alvo.iterdir())
                  if v.suffix.lower() in EXTENSOES]
    else:
        pastas = [pasta_do_video(alvo)]
    if samples_novos or any(_precisa_ollama(p, refazer) for p in pastas):
        _checar_ollama_ou_saia()

    if samples_novos:
        processar_samples()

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
                pulados.append({"nome": video.name, "status": "pulado",
                                "tempos": {}, "cortes": _contar_cortes(pasta),
                                "erro": None})
                continue
            try:
                estatisticas = processar_video(video, refazer)
                concluidos.append({"nome": video.name, "status": "concluido",
                                   "erro": None, **estatisticas})
            except Exception as erro:
                # Um erro não pode parar os outros.
                print(f"ERRO em {video.name}: {erro}")
                logging.exception("erro ao processar %s", video)
                # Passo 40: etapa e tempos parciais vieram com o erro.
                etapa_falhou = getattr(erro, "etapa", "?")
                com_erro.append({"nome": video.name, "status": "erro",
                                 "tempos": getattr(erro, "tempos_parciais", {}),
                                 "cortes": _contar_cortes(pasta),
                                 "erro": f"etapa {etapa_falhou}: {erro}"})
        # Passo 25: resumo do lote.
        print(f"Resumo do lote: {len(concluidos)} concluído(s), "
              f"{len(pulados)} pulado(s), {len(com_erro)} com erro")
        if com_erro:
            print("Com erro: " + ", ".join(r["nome"] for r in com_erro))
        # Passo 40: tempo por etapa, total de cortes e erros em saida/resumo.txt.
        _escrever_resumo(Path("saida") / "resumo.txt",
                         concluidos + pulados + com_erro)
        print("Resumo gravado em saida/resumo.txt")
    else:
        processar_video(alvo, refazer)


if __name__ == "__main__":
    main()