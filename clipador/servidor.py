"""Passo 66: servidor local (FastAPI) da interface nova. Sobe só em
127.0.0.1 e expõe os vídeos de `videos/`, os cortes e a transcrição de cada
um. A lógica de decisão é a mesma da revisão Gradio (`revisar.py`):
mudar os tempos grava `inicio_ia`/`fim_ia` + `ajustado_manualmente` na
primeira mudança (tolerância de 0.05 s); mudar textos marca
`textos_editados` e grava `clipes/corte_XXX.txt`; o corte manual tem
origem "manual", nota 10 e status "aprovado"; DELETE só apaga corte manual.
Não muda a lógica do pipeline — só lê e grava os mesmos JSON."""

import hashlib
import json
import logging
import os
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

import main
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from clipador import audio, compilar, cortar, legendas, notas
# Passo 75: regras compartilhadas com a revisão Gradio (`revisar.py`) — ficam
# num módulo próprio para sobreviver quando `revisar.py` for apagado.
from clipador.regras import (mudou_tempos as _mudou_tempos,
                             redistribuir_palavras as _redistribuir_palavras)
from clipador.util import (_args_codec, duracao, ler_json, ler_progresso,
                           pasta_do_video, salvar_json)

# Passo 66: um pedido por vez (escrita em cortes.json nunca concorre).
_TRAVA = threading.Lock()
# Passo 67: gerar o proxy uma única vez mesmo com pedidos concorrentes.
_TRAVA_PROXY = threading.Lock()
# Passo 83: proxies gerados em segundo plano — um registro por nome de vídeo
# ({"thread": Thread, "valor": float|None}); a página mostra "Preparando o
# vídeo… X%" lendo a rota /proxy.
_PROXIES: dict[str, dict] = {}
# Passo 82: os quadros da linha do tempo rodam `ffmpeg -ss t -frames:v 1`;
# no máximo dois por vez (arrastar as alças dispara vários pedidos).
_SEM_QUADROS = threading.Semaphore(2)
# Passo 73: subprocesso do pipeline por vídeo ("Processar") — no máximo um
# rodando por vídeo; o dicionário guarda o último Popen (código de saída
# depois de terminar) para a rota /processamento responder.
_PROCESSOS: dict[str, subprocess.Popen] = {}
_TRAVA_PROCESSOS = threading.Lock()
# Passo 74: exportação por vídeo ("Exportar aprovados") — um thread por vídeo
# renderiza os aprovados em saida/<nome>/prontos/; o dicionário guarda o estado
# ({rodando, total, feitos, erros}) para a barra "3 de 12" da página.
_EXPORTACOES: dict[str, dict] = {}
_TRAVA_EXPORTACOES = threading.Lock()

# Passo 66: limites de duração de um clipe (em segundos), válidos para o
# corte manual e para ajustar os tempos de um corte existente.
CLIPES_MINIMO = 3.0
CLIPES_MAXIMO = 180.0

# Passo 50 (mesmos tipos de `revisar.py`): valores do radio "Tipo".
TIPOS_CORTE = ("engracado", "interessante")

# Passo 66: status possíveis em cortes.json.
STATUS_VALIDOS = ("pendente", "aprovado", "descartado")

PASTA_WEB = Path(__file__).resolve().parent / "web"

# Passo 79: registro dos vídeos escolhidos pelo seletor nativo (o vídeo em si
# NUNCA é copiado — lives são enormes; só o caminho vai para `dados/videos.json`
# com um `id` estável). O registro só é feito por `janela.py` (seletor nativo):
# nenhuma rota HTTP aceita caminho.
PASTA_DADOS = Path("dados")
ARQUIVO_VIDEOS = PASTA_DADOS / "videos.json"


class CorpoPatch(BaseModel):
    """Passo 66: campos que o PATCH de um corte aceita (só os enviados).
    Passo 77: `motivo_usuario` (texto livre, opcional) e `marcas` substituem
    a lista fixa de motivos; `motivo_descarte`/`motivo_texto` continuam
    aceitos para a interface antiga."""
    inicio: float | None = None
    fim: float | None = None
    status: str | None = None
    categoria: str | None = None
    titulo: str | None = None
    descricao: str | None = None
    tags: list[str] | str | None = None
    motivo_usuario: str | None = None
    marcas: list[str] | None = None
    motivo_descarte: str | None = None
    motivo_texto: str | None = None


class CorpoManual(BaseModel):
    """Passo 66: corpo do POST de corte manual."""
    inicio: float
    fim: float
    motivo: str | None = None


class CorpoFalas(BaseModel):
    """Passo 72: correção do texto de uma fala (mesma regra de `salvar_texto`
    de `revisar.py`)."""
    texto: str


def _id_do_caminho(caminho: Path) -> str:
    """Passo 79: `id` estável do vídeo — sha1 do caminho absoluto (12 chars).
    O mesmo arquivo sempre gera o mesmo id, mesmo em outro dia."""
    absoluto = str(Path(caminho).resolve()).lower()
    return hashlib.sha1(absoluto.encode("utf-8")).hexdigest()[:12]


def _ler_registro() -> list[dict]:
    """Passo 79: lê `dados/videos.json` (lista vazia se não existe ou está
    corrompido — o registro se reconstrói quando o usuário escolher de novo)."""
    caminho = ARQUIVO_VIDEOS
    if not caminho.is_file():
        return []
    try:
        dados = ler_json(caminho)
    except (OSError, ValueError):
        return []
    if not isinstance(dados, list):
        return []
    return [entrada for entrada in dados if isinstance(entrada, dict)]


def registrar_video(caminho: str | Path) -> dict:
    """Passo 79: registra o caminho de um vídeo escolhido no seletor nativo.
    NÃO copia o arquivo: grava caminho, nome e um `id` em `dados/videos.json`.
    Caminhos repetidos não viram registros duplicados. Devolve
    {id, nome, caminho, tem_cortes}; `ValueError` quando o caminho não é um
    vídeo válido (não existe ou extensão fora de `main.EXTENSOES`)."""
    video = Path(caminho)
    if (not video.is_file()
            or video.suffix.lower() not in main.EXTENSOES):
        raise ValueError(f"Arquivo de vídeo inválido: {caminho}")
    registro = _ler_registro()
    caminho_absoluto = str(video.resolve())
    for entrada in registro:
        caminho_reg = entrada.get("caminho")
        if caminho_reg and str(Path(caminho_reg)).lower() == caminho_absoluto.lower():
            # Já registrado: devolve o mesmo id (sem duplicar).
            video_registrado = Path(caminho_reg)
            return {
                "id": entrada.get("id") or _id_do_caminho(video_registrado),
                "nome": video_registrado.name,
                "caminho": caminho_reg,
                "tem_cortes": (pasta_do_video(video_registrado)
                               / "cortes.json").exists(),
            }
    entrada = {
        "id": _id_do_caminho(video),
        "nome": video.name,
        "caminho": caminho_absoluto,
    }
    registro.append(entrada)
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    salvar_json(ARQUIVO_VIDEOS, registro)
    return {
        "id": entrada["id"],
        "nome": video.name,
        "caminho": caminho_absoluto,
        "tem_cortes": (pasta_do_video(video) / "cortes.json").exists(),
    }


def _video_ou_404(nome: str) -> tuple[Path, Path]:
    """Passo 66: `{nome}` só pode ser um arquivo que existe em `videos/`
    (sem caminho atravessando pastas). Devolve (caminho do vídeo, pasta de
    saída) ou levanta 404.
    Passo 79: `{nome}` também pode ser o `id` (ou o nome) de um vídeo
    registrado pelo seletor nativo — nesse caso usa o caminho absoluto do
    registro (o arquivo Some -> 404). Sem registro, mantém o comportamento
    antigo (`videos/{nome}`)."""
    # Passo 79: tenta resolver pelo registro (id ou nome exato).
    for entrada in _ler_registro():
        if nome == entrada.get("id") or nome == entrada.get("nome"):
            caminho = entrada.get("caminho")
            if not caminho or not Path(caminho).is_file():
                raise HTTPException(status_code=404,
                                    detail=f"Vídeo não encontrado: {nome}")
            video = Path(caminho)
            return video, pasta_do_video(video)
    if (not nome or "/" in nome or "\\" in nome
            or nome in (".", "..") or Path(nome).name != nome):
        raise HTTPException(status_code=404, detail="Vídeo não encontrado.")
    video = Path("videos") / nome
    if not video.is_file() or video.suffix.lower() not in main.EXTENSOES:
        raise HTTPException(status_code=404, detail=f"Vídeo não encontrado: {nome}")
    return video, pasta_do_video(video)


def _duracao_video(video: Path, pasta: Path) -> float | None:
    """Passo 66: duração do vídeo. Usa o ffprobe; se ele falhar (ou não
    existir), tenta a `duracao` gravada em `transcricao.json`. None quando
    não dá para saber."""
    try:
        return duracao(video)
    except (OSError, ValueError, subprocess.SubprocessError):
        caminho = pasta / "transcricao.json"
        if caminho.exists():
            try:
                valor = ler_json(caminho).get("duracao")
                if isinstance(valor, (int, float)) and valor > 0:
                    return float(valor)
            except (OSError, ValueError):
                pass
    return None


def _etapa_atual(pasta: Path) -> str:
    """Passo 66: etapa atual do vídeo — a primeira de `main.ETAPAS` ainda
    sem "concluido" em `progresso.json`; "concluido" quando todas passaram."""
    progresso = ler_progresso(pasta)
    for etapa in main.ETAPAS:
        if progresso.get(etapa) != "concluido":
            return etapa
    return "concluido"


def _processo_ativo(nome: str) -> subprocess.Popen | None:
    """Passo 73: o subprocesso ainda em execução deste vídeo (ou None)."""
    proc = _PROCESSOS.get(nome)
    if proc is not None and proc.poll() is None:
        return proc
    return None


def _garantir_leitura(nome: str) -> None:
    """Passo 73: enquanto o pipeline roda, a página só lê — qualquer escrita
    em cortes.json/transcricao.json devolve 409 (o processo pode reescrever
    os mesmos arquivos e perder a edição feita na tela). Passo 74: o mesmo
    vale durante o Exportar, que grava `arquivo` dos clipes em cortes.json."""
    if _processo_ativo(nome) is not None:
        raise HTTPException(
            status_code=409,
            detail="Este vídeo está sendo processado. "
                   "Espere terminar para editar.")
    estado = _EXPORTACOES.get(nome)
    if estado is not None and estado.get("rodando"):
        raise HTTPException(
            status_code=409,
            detail="Este vídeo está sendo exportado. "
                   "Espere terminar para editar.")


def _linhas_do_log(pasta: Path, limite: int = 300) -> list[str]:
    """Passo 73: as últimas linhas não vazias de `processamento.log`
    (lista vazia quando ainda não existe)."""
    caminho = pasta / "processamento.log"
    if not caminho.is_file():
        return []
    try:
        texto = caminho.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    linhas = [linha for linha in texto.splitlines() if linha.strip()]
    return linhas[-limite:]


def _aviso_do_log(pasta: Path, codigo: int | None) -> str | None:
    """Passo 73: quando o processamento falhou, um aviso legível — `main.py`
    escreve "FALHA: ..." no log quando algo quebra (Ollama fechado, modelo
    faltando etc.)."""
    if codigo is None or codigo == 0:
        return None
    falhas = [linha for linha in _linhas_do_log(pasta, limite=10 ** 6)
              if "FALHA" in linha]
    if falhas:
        return " | ".join(falhas[-3:])
    return (f"O processamento terminou com erro (código {codigo}). "
            "Veja o log para os detalhes.")


def _blocos_de_notas(pasta: Path) -> dict | None:
    """Passo 80: progresso da etapa "Encontrar momentos" — quantos blocos já
    foram concluídos de um total ("bloco 12 de 100"). Lê
    `notas_parciais.json` (uma entrada por bloco concluído, Passo 76) e o
    total pela duração da transcrição. None quando ainda não há transcrição
    (a etapa nem começou)."""
    caminho_transcricao = pasta / "transcricao.json"
    if not caminho_transcricao.is_file():
        return None
    try:
        transcricao = ler_json(caminho_transcricao)
        duracao_total = float(transcricao.get("duracao", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    total = len(notas._montar_blocos(duracao_total))
    feitos = 0
    caminho_parciais = pasta / "notas_parciais.json"
    if caminho_parciais.is_file():
        try:
            parciais = ler_json(caminho_parciais)
            feitos = len(parciais) if isinstance(parciais, dict) else 0
        except (OSError, ValueError):
            feitos = 0
    return {"feitos": feitos, "total": total}


def _executar_exportacao(nome: str, video: Path, pasta: Path) -> None:
    """Passo 74: exporta os cortes aprovados — `cortar.cortar_um` corta o
    clipe, `legendas.gerar_uma` renderiza o vertical com legenda e um .txt
    (título, descrição, #tags) vai junto, tudo em `saida/<nome>/prontos/`.
    Erro em um clipe fica registrado em `erros` sem parar os outros. O corpo
    da função roda num thread; só mexe em `_EXPORTACOES[nome]`."""
    estado = _EXPORTACOES[nome]
    try:
        cortes = ler_json(pasta / "cortes.json")
        transcricao = ler_json(pasta / "transcricao.json")
    except (OSError, ValueError) as erro:
        estado["erros"].append(f"Sem cortes.json/transcricao.json: {erro}")
        estado["rodando"] = False
        return
    aprovados = [corte for corte in cortes
                 if corte.get("status") == "aprovado"]
    estado["total"] = len(aprovados)

    prontos = pasta / "prontos"
    prontos.mkdir(parents=True, exist_ok=True)
    # Passo 56 (mesma ideia): apaga o que foi exportado antes — o corte pode
    # ter sido reeditado e um arquivo velho não pode continuar na pasta.
    for antigo in prontos.glob("corte_*"):
        try:
            antigo.unlink()
        except OSError:
            pass

    for corte in aprovados:
        try:
            cortar.cortar_um(video, pasta, corte)
            arquivo = corte.get("arquivo")
            if not arquivo or not Path(arquivo).exists():
                raise ValueError("corte sem clipe renderizado.")
            destino = prontos / f"corte_{corte['id']:03d}.mp4"
            legendas.gerar_uma(Path(arquivo), corte, transcricao,
                               pasta, destino)
            # O .txt segue o formato de `textos.salvar_txt`: título,
            # descrição e #tags (a pasta é outra, o conteúdo é o mesmo).
            tags = corte.get("tags") or []
            if isinstance(tags, str):
                tags = tags.split(",")
            partes = [(corte.get("titulo") or "").strip(),
                      (corte.get("descricao") or "").strip()]
            linha_tags = " ".join(f"#{t.strip().lstrip('#')}"
                                  for t in tags if t.strip())
            if linha_tags:
                partes.append(linha_tags)
            (prontos / f"corte_{corte['id']:03d}.txt").write_text(
                "\n\n".join(partes) + "\n", encoding="utf-8")
        except Exception as erro:
            estado["erros"].append(f"Corte {corte.get('id')}: {erro}")
        estado["feitos"] += 1

    # `cortar_um` gravou `arquivo` nos cortes aprovados: salva o JSON para a
    # página (e o pipeline) verem os caminhos.
    try:
        with _TRAVA:
            salvar_json(pasta / "cortes.json", cortes)
    except OSError:
        pass

    # Passo 84: se sobrou ao menos um vertical pronto, junta tudo em
    # `prontos/compilado.mp4` (mesmo cuidado de áudio do Passo 47). Erro do
    # compilado vai para `erros` sem atrapalhar os clipes que já saíram.
    if list(prontos.glob("corte_*.mp4")):
        try:
            compilar.juntar_verticais(prontos)
        except Exception as erro:
            estado["erros"].append(f"Compilado: {erro}")

    estado["rodando"] = False


def _validar_tempos(inicio: float, fim: float, duracao_total: float | None) -> str | None:
    """Passo 66: valida os tempos de um clipe. Devolve a mensagem de erro ou
    None quando está tudo certo: 0 <= início < fim <= duração do vídeo e
    duração entre 3 e 180 segundos."""
    if duracao_total is None:
        return "Não foi possível determinar a duração do vídeo."
    if not 0 <= inicio < fim:
        return (f"Tempos inválidos (início={inicio}, fim={fim}; "
                f"precisa 0 <= Início < Fim).")
    if fim > duracao_total:
        return (f"fim={fim:.2f}s passa do fim do vídeo "
                f"({duracao_total:.2f}s).")
    if fim - inicio < CLIPES_MINIMO:
        return f"O clipe precisa ter pelo menos {CLIPES_MINIMO:.0f} segundos."
    if fim - inicio > CLIPES_MAXIMO:
        return f"O clipe precisa ter no máximo {CLIPES_MAXIMO:.0f} segundos."
    return None


def _cortes_ou_404(pasta: Path) -> tuple[list[dict], Path]:
    """Passo 66: lê cortes.json ou devolve 404 (vídeo sem corte nenhum)."""
    caminho = pasta / "cortes.json"
    if not caminho.exists():
        raise HTTPException(status_code=404, detail="Nenhum corte para este vídeo.")
    return ler_json(caminho), caminho


def _codec_e_navegavel(video: Path) -> bool:
    """Passo 67: H.264 com AAC dentro de MP4 o navegador toca nativo (com
    Range, para pular). Qualquer outra combinação precisa de proxy. Se o
    ffprobe não responder, assume que pode — sem ffmpeg não haveria proxy."""
    try:
        resultado = subprocess.run(
            ["ffprobe", "-v", "error",
             "-show_entries", "stream=codec_type,codec_name",
             "-show_entries", "format=format_name",
             "-of", "json", str(video)],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace",
        )
        info = json.loads(resultado.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return True
    formato = (info.get("format") or {}).get("format_name", "")
    if "mp4" not in formato:
        return False
    video_codec = None
    audio_codec = None
    for stream in info.get("streams", []):
        if stream.get("codec_type") == "video" and video_codec is None:
            video_codec = stream.get("codec_name")
        elif stream.get("codec_type") == "audio" and audio_codec is None:
            audio_codec = stream.get("codec_name")
    # Sem faixa de áudio também dá para servir (o player fica mudo).
    return video_codec == "h264" and audio_codec in (None, "aac")


def _duracao_conhecida(video: Path, pasta: Path) -> float | None:
    """Passo 83: duração conhecida para o progresso do proxy — primeiro o
    `transcricao.json`, depois o ffprobe. Sem nenhuma das duas, `None` (a
    página mostra "Preparando o vídeo…" sem percentual)."""
    caminho = pasta / "transcricao.json"
    if caminho.exists():
        try:
            valor = ler_json(caminho).get("duracao")
            if valor:
                return float(valor)
        except (OSError, ValueError):
            pass
    try:
        resultado = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(video)],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace")
        valor = (json.loads(resultado.stdout).get("format")
                 or {}).get("duration")
        if valor and valor != "N/A":
            return float(valor)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _gerar_proxy(video: Path, destino: Path,
                 progresso: dict | None = None) -> None:
    """Passo 67: transcodifica para 720p H.264/AAC com o filtro de áudio do
    Passo 64 (mesmas faixas e filtro de `audio.py`) e o codec de
    `util._args_codec()` (Passo 83: NVENC quando há GPU, senão libx264).
    Com `progresso`, lê `-progress pipe:1` e mantém `progresso["valor"]`
    no percentual (0–99; quem chama completa com 100)."""
    args = ["ffmpeg", "-y", "-i", str(video), "-vf", "scale=-2:720"]
    faixas = audio.faixas_a_usar(video)
    if len(faixas) == 1:
        args += ["-map", f"0:a:{faixas[0]}",
                 "-af", "aresample=async=1:first_pts=0"]
    else:
        entradas = "".join(f"[0:a:{i}]" for i in faixas)
        filtro = (f"{entradas}amix=inputs={len(faixas)}:normalize=0,"
                  f"aresample=async=1:first_pts=0,"
                  f"loudnorm=I=-14:TP=-1.5:LRA=11[a]")
        args += ["-filter_complex", filtro, "-map", "[a]"]
    args += [*_args_codec(), "-c:a", "aac", "-b:a", "128k",
             "-movflags", "+faststart"]
    if progresso is None:
        args += [str(destino)]
        subprocess.run(args, check=True)
        return
    args += ["-nostats", "-progress", "pipe:1", str(destino)]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True,
                            encoding="utf-8", errors="replace")
    total = _duracao_conhecida(video, destino.parent)
    try:
        for linha in proc.stdout:
            linha = linha.strip()
            # `out_time_ms` do ffmpeg está em microssegundos (quirk antigo).
            if linha.startswith("out_time_ms="):
                micros = int(linha.split("=", 1)[1])
                if total:
                    progresso["valor"] = min(99.0, micros / 1e6 / total * 100)
    finally:
        codigo = proc.wait()
    if codigo != 0:
        raise subprocess.SubprocessError(f"ffmpeg devolveu o código {codigo}.")


def _iniciar_proxy(video: Path, pasta: Path, nome: str) -> None:
    """Passo 83: dispara a geração do `proxy.mp4` em segundo plano (uma
    única vez — pedidos concorrentes dividem a mesma thread; tudo dentro da
    trava para não haver janela com `thread` ainda `None`). Quando falha,
    marca `erro` e para de tentar — o `/midia` passa a servir o original."""
    with _TRAVA_PROXY:
        estado = _PROXIES.get(nome)
        if estado is not None and (estado["erro"]
                                   or (estado["thread"] is not None
                                       and estado["thread"].is_alive())):
            return
        estado = {"thread": None, "valor": None, "erro": False}
        _PROXIES[nome] = estado

        def _trabalho() -> None:
            tmp = pasta / "proxy.tmp.mp4"
            try:
                _gerar_proxy(video, tmp, estado)
                tmp.replace(pasta / "proxy.mp4")
                estado["valor"] = 100.0
            except (OSError, subprocess.SubprocessError) as erro:
                print(f"Proxy não gerado ({erro}); servindo o vídeo original.")
                estado["erro"] = True
                tmp.unlink(missing_ok=True)

        estado["thread"] = threading.Thread(target=_trabalho, daemon=True)
        estado["thread"].start()


def _quadro_para_serve(video: Path, pasta: Path, t: float) -> Path:
    """Passo 82: um quadro do vídeo em JPG de 160px de largura, em cache em
    `saida/<nome>/quadros_linha/` (um arquivo por tempo, já arredondado a
    0,1 s). No máximo dois `ffmpeg` por vez. O tempo nunca é negativo e,
    quando a duração se conhece (transcricao.json), não passa do fim."""
    t = max(0.0, float(t))
    duracao = None
    caminho_transcricao = pasta / "transcricao.json"
    if caminho_transcricao.exists():
        try:
            valor = ler_json(caminho_transcricao).get("duracao")
            if isinstance(valor, (int, float)) and valor > 0:
                duracao = float(valor)
        except (OSError, ValueError):
            pass
    if duracao is not None:
        t = min(t, max(0.0, duracao - 0.1))
    t = round(t, 1)
    pasta_quadros = pasta / "quadros_linha"
    caminho = pasta_quadros / f"quadro_{t:.1f}.jpg"
    if caminho.exists():
        return caminho
    with _SEM_QUADROS:
        if not caminho.exists():
            pasta_quadros.mkdir(parents=True, exist_ok=True)
            tmp = pasta_quadros / f"tmp_{t:.1f}_{threading.get_ident()}.jpg"
            args = ["ffmpeg", "-y", "-ss", f"{t:.1f}", "-i", str(video),
                    "-frames:v", "1", "-vf", "scale=160:-2", "-q:v", "5",
                    str(tmp)]
            try:
                subprocess.run(args, check=True, capture_output=True)
                if not tmp.is_file():
                    raise subprocess.SubprocessError("quadro não gerado")
                tmp.replace(caminho)
            except (OSError, subprocess.SubprocessError) as erro:
                tmp.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=422,
                    detail=f"Não consegui gerar o quadro em {t:.1f}s: {erro}")
    return caminho


def _picos_de_wav(caminho: Path) -> list[float]:
    """Passo 67: um pico por janela de 0,1 s a partir do `audio.wav` (mono
    16 kHz), normalizado entre 0 e 1."""
    import wave

    import numpy as np
    with wave.open(str(caminho), "rb") as wav:
        taxa = wav.getframerate()
        dados = wav.readframes(wav.getnframes())
    amostras = np.frombuffer(dados, dtype="<i2").astype(np.float32) / 32767.0
    janela = max(1, round(taxa * 0.1))
    janelas_completas = len(amostras) // janela
    if not janelas_completas:
        return []
    quadros = amostras[: janelas_completas * janela].reshape(janelas_completas, janela)
    picos = np.abs(quadros).max(axis=1)
    return [round(float(p), 3) for p in picos]


def _grupos_de_legendas(pasta: Path) -> list:
    """Passo 69: grupos de legenda prontos para a prévia vertical — mesmas
    regras de `legendas.py` (`_agrupar`), com as palavras em maiúsculas e os
    tempos absolutos do vídeo (a prévia toca o VOD inteiro)."""
    caminho = pasta / "transcricao.json"
    if not caminho.exists():
        return []
    transcricao = ler_json(caminho)
    palavras = []
    for seg in transcricao.get("segmentos", []):
        for p in seg.get("palavras", []):
            palavras.append((p["inicio"], p["fim"], p["palavra"].strip().upper()))
    palavras.sort(key=lambda p: p[0])
    return [[{"inicio": w[0], "fim": w[1], "palavra": w[2]} for w in grupo]
            for grupo in legendas._agrupar(palavras)]


# Passo 75: atraso antes de o servidor morrer depois do POST /api/encerrar —
# dá tempo da página receber a resposta antes de a conexão cair.
_ATRASO_ENCERRAR = 0.5


def _matar_pid(pid: int) -> None:
    """Passo 75: mata um processo e os filhos — no Windows os ffmpeg filhos do
    pipeline vão junto com o `taskkill /T /F`; nos outros sistemas, SIGKILL.
    Erro de processo já morto é ignorado."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True)
        else:
            os.kill(pid, 9)
    except OSError:
        pass


def encerrar_servidor() -> None:
    """Passo 75/85: mata o pipeline (o `main.py` em andamento leva os ffmpeg
    filhos), o próprio servidor e os ffmpeg que ele lançou direto (proxy,
    quadro, exportação — sem isso o `os._exit` os deixaria órfãos). O POST
    /api/encerrar chama com atraso para a página receber a resposta; fechar a
    janela do Clipador mata a árvore do servidor direto no `janela.py`
    (mesmo `taskkill /T /F`)."""
    with _TRAVA_PROCESSOS:
        pids = [proc.pid for proc in _PROCESSOS.values()
                if proc.poll() is None]
    for pid in pids:
        _matar_pid(pid)
    # Passo 85: a própria árvore do servidor vai junto (taskkill /T /F leva
    # todos os descendentes; fora do Windows, SIGKILL em nós mesmos).
    _matar_pid(os.getpid())
    os._exit(0)


def criar_app() -> FastAPI:
    """Passo 66: monta o app FastAPI com as rotas da API."""
    app = FastAPI(title="Clipador")

    @app.get("/")
    def pagina():
        return FileResponse(PASTA_WEB / "index.html")

    # Passo 68: app.js e estilo.css servidos da própria pasta web.
    app.mount("/web", StaticFiles(directory=PASTA_WEB), name="web")

    @app.get("/api/videos")
    def videos():
        """Passo 66: cada arquivo de `videos/` com nome, duração, etapa
        atual e quantidade de cortes."""
        pasta_videos = Path("videos")
        if not pasta_videos.is_dir():
            return []
        lista = []
        for video in sorted(pasta_videos.iterdir()):
            if (not video.is_file()
                    or video.suffix.lower() not in main.EXTENSOES):
                continue
            pasta = pasta_do_video(video)
            caminho_cortes = pasta / "cortes.json"
            quantidade = 0
            if caminho_cortes.exists():
                try:
                    quantidade = len(ler_json(caminho_cortes))
                except (OSError, ValueError):
                    quantidade = 0
            lista.append({
                "nome": video.name,
                "duracao": _duracao_video(video, pasta),
                "etapa": _etapa_atual(pasta),
                "cortes": quantidade,
            })
        return lista

    @app.get("/api/videos/{nome}/cortes")
    def cortes(nome: str):
        """Passo 66: lista de cortes do vídeo (vazia se ainda não há)."""
        _video, pasta = _video_ou_404(nome)
        caminho = pasta / "cortes.json"
        if not caminho.exists():
            return []
        return ler_json(caminho)

    @app.get("/api/videos/{nome}/transcricao")
    def transcricao(nome: str):
        """Passo 66: transcrição do vídeo (segmentos vazios se ainda não há)."""
        _video, pasta = _video_ou_404(nome)
        caminho = pasta / "transcricao.json"
        if not caminho.exists():
            return {"duracao": None, "segmentos": []}
        return ler_json(caminho)

    @app.get("/api/videos/{nome}/legendas")
    def legendas(nome: str):
        """Passo 69: grupos de legenda prontos para o canvas vertical
        (reaproveita `_agrupar` de `legendas.py`; vazio sem transcrição)."""
        _video, pasta = _video_ou_404(nome)
        return _grupos_de_legendas(pasta)

    @app.get("/api/videos/{nome}/eventos")
    def eventos(nome: str):
        """Passo 71: marcas de RISADA/GRITO da linha ampliada
        (`eventos.json`; vazio quando o vídeo ainda não tem eventos)."""
        _video, pasta = _video_ou_404(nome)
        caminho = pasta / "eventos.json"
        if not caminho.exists():
            return []
        return ler_json(caminho)

    @app.get("/api/videos/{nome}/midia")
    def midia(nome: str):
        """Passo 67/83: o arquivo de vídeo para o `<video>` do navegador.
        `FileResponse` responde a `Range` (status 206), então pular dentro
        do vídeo funciona. Serve o proxy 720p quando já existe, ou o
        original quando o codec é H.264/AAC em MP4; senão 503 — o proxy é
        gerado em segundo plano e a página mostra "Preparando o vídeo… X%"
        (rota `/proxy`)."""
        video, pasta = _video_ou_404(nome)
        proxy = pasta / "proxy.mp4"
        if proxy.exists():
            return FileResponse(proxy, media_type="video/mp4")
        if _codec_e_navegavel(video):
            return FileResponse(video, media_type="video/mp4")
        _iniciar_proxy(video, pasta, nome)
        estado = _PROXIES.get(nome) or {}
        if estado.get("erro"):
            # Geração do proxy falhou: serve o original com o que se tem —
            # se o navegador não conseguir tocar, o erro do `<video>`
            # aparece na tela (Passo 83).
            return FileResponse(video, media_type="video/mp4")
        raise HTTPException(status_code=503, detail="Preparando o vídeo…")

    @app.get("/api/videos/{nome}/proxy")
    def proxy(nome: str):
        """Passo 83: estado da preparação do vídeo — `necessario` (o codec
        não é H.264/AAC em MP4), `pronto` (já existe proxy ou não é preciso)
        e `progresso` (0–100 enquanto gera em segundo plano). A página usa
        isto para mostrar "Preparando o vídeo… X%" antes de carregar o
        `<video>`."""
        video, pasta = _video_ou_404(nome)
        if (pasta / "proxy.mp4").exists():
            return {"necessario": True, "pronto": True, "progresso": 100.0}
        if _codec_e_navegavel(video):
            return {"necessario": False, "pronto": True, "progresso": None}
        _iniciar_proxy(video, pasta, nome)
        estado = _PROXIES.get(nome) or {}
        if estado.get("erro"):
            # A geração falhou: a página carrega a mídia (o `/midia` serve o
            # original) e, se o navegador não tocar, o erro aparece na tela.
            return {"necessario": True, "pronto": True, "progresso": None}
        return {"necessario": True, "pronto": False,
                "progresso": estado.get("valor")}

    @app.get("/api/videos/{nome}/onda")
    def onda(nome: str):
        """Passo 67: um pico a cada 0,1 s calculado do `audio.wav` e salvo
        em `picos.json` (a segunda vez já vem do cache)."""
        _video, pasta = _video_ou_404(nome)
        caminho = pasta / "picos.json"
        if caminho.exists():
            return ler_json(caminho)
        audio_wav = pasta / "audio.wav"
        if not audio_wav.is_file():
            raise HTTPException(
                status_code=404,
                detail="Este vídeo ainda não tem audio.wav (etapa áudio).")
        picos = _picos_de_wav(audio_wav)
        salvar_json(caminho, picos)
        return picos

    @app.get("/api/videos/{nome}/quadro")
    def quadro(nome: str, t: float):
        """Passo 82: um JPG de 160px do vídeo no tempo `t`, em cache em
        `saida/<nome>/quadros_linha/` (no máximo dois `ffmpeg` por vez).
        A linha do tempo usa o quadro como fundo e mostra o quadro do
        ponto arrastado."""
        video, pasta = _video_ou_404(nome)
        caminho = _quadro_para_serve(video, pasta, t)
        return FileResponse(caminho, media_type="image/jpeg")

    @app.post("/api/videos/{nome}/processar", status_code=202)
    def processar(nome: str):
        """Passo 73: roda o pipeline inteiro (`python main.py <video>`) em
        segundo plano; a saída (stdout e stderr) vai para
        `saida/<nome>/processamento.log`. Um vídeo por vez; enquanto roda,
        a página fica só de leitura (as escritas devolvem 409)."""
        video, pasta = _video_ou_404(nome)
        with _TRAVA_PROCESSOS:
            if _processo_ativo(nome) is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Este vídeo já está sendo processado.")
            log = open(pasta / "processamento.log", "w", encoding="utf-8")
            ambiente = dict(os.environ)
            ambiente["PYTHONIOENCODING"] = "utf-8"
            ambiente["PYTHONUNBUFFERED"] = "1"
            proc = subprocess.Popen(
                [sys.executable, main.__file__, str(video)],
                stdout=log, stderr=subprocess.STDOUT, env=ambiente)
            _PROCESSOS[nome] = proc

            def _esperar() -> None:
                # Thread daemon só para reapar o processo e fechar o log.
                proc.wait()
                log.close()

            threading.Thread(target=_esperar, daemon=True).start()
        return {"processando": True, "etapa": _etapa_atual(pasta)}

    @app.get("/api/videos/{nome}/processamento")
    def processamento(nome: str):
        """Passo 73: estado do processamento — se está rodando, etapa atual,
        código de saída (None enquanto roda ou nunca rodou), aviso legível
        quando falhou e as últimas 300 linhas do log.
        Passo 80: `ordem` (as etapas de `main.ETAPAS`, na ordem da tela) e
        `blocos` (progresso de "Encontrar momentos": feitos/total, ou None
        antes da transcrição existir) para a lista de etapas da página."""
        _video, pasta = _video_ou_404(nome)
        proc = _PROCESSOS.get(nome)
        codigo = proc.poll() if proc is not None else None
        return {
            "processando": _processo_ativo(nome) is not None,
            "etapa": _etapa_atual(pasta),
            "codigo": codigo,
            "aviso": _aviso_do_log(pasta, codigo),
            "linhas": _linhas_do_log(pasta),
            "ordem": main.ETAPAS,
            "blocos": _blocos_de_notas(pasta),
        }

    @app.patch("/api/videos/{nome}/cortes/{corte_id}")
    def atualizar_corte(nome: str, corte_id: int, corpo: CorpoPatch):
        """Passo 66: muda os campos enviados do corte. Tempos seguem a regra
        da revisão (primeira mudança grava `inicio_ia`/`fim_ia` e marca
        `ajustado_manualmente`); status valida/categoria e motivos; textos
        marcam `textos_editados` e gravam o `corte_XXX.txt`."""
        video, pasta = _video_ou_404(nome)
        _garantir_leitura(nome)  # Passo 73: só de leitura enquanto processa.
        with _TRAVA:
            cortes, caminho = _cortes_ou_404(pasta)
            corte = next((c for c in cortes if c.get("id") == corte_id), None)
            if corte is None:
                raise HTTPException(status_code=404,
                                    detail=f"Corte {corte_id} não encontrado.")

            # Passo 66: início/fim com validação e regras de `revisar.py`.
            if corpo.inicio is not None or corpo.fim is not None:
                inicio = corte["inicio"] if corpo.inicio is None else corpo.inicio
                fim = corte["fim"] if corpo.fim is None else corpo.fim
                erro = _validar_tempos(inicio, fim, _duracao_video(video, pasta))
                if erro:
                    raise HTTPException(status_code=422, detail=erro)
                if _mudou_tempos(corte, inicio, fim):
                    # Passo 44: primeira mudança guarda os originais da IA.
                    if "inicio_ia" not in corte:
                        corte["inicio_ia"] = corte["inicio"]
                        corte["fim_ia"] = corte["fim"]
                    corte["inicio"] = inicio
                    corte["fim"] = fim
                    corte["ajustado_manualmente"] = True

            # Passo 50: tipo (categoria) do corte.
            if corpo.categoria is not None:
                if corpo.categoria not in TIPOS_CORTE:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Tipo inválido: {corpo.categoria} "
                               f"(use {' ou '.join(TIPOS_CORTE)}).")
                corte["categoria"] = corpo.categoria

            # Passo 29/51/77: status e campos de descarte. O `motivo` é da IA
            # e nunca é sobrescrito; o motivo escrito do usuário vai em
            # `motivo_usuario` (aprovar e desaprovar). Campos antigos
            # `motivo_descarte`/`motivo_texto` continuam aceitos.
            if corpo.status is not None:
                if corpo.status not in STATUS_VALIDOS:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Status inválido: {corpo.status} "
                               f"(use {' / '.join(STATUS_VALIDOS)}).")
                corte["status"] = corpo.status
                corte["avaliado_em"] = datetime.now().isoformat()
                if corpo.status == "aprovado":
                    # Passo 51: aprovar limpa os campos de descarte antigos.
                    corte.pop("motivo_descarte", None)
                    corte.pop("motivo_texto", None)
                else:
                    if corpo.motivo_descarte is not None:
                        # Passo 77: sem lista fixa — o texto vale como veio.
                        corte["motivo_descarte"] = corpo.motivo_descarte
                        # Passo 51: "outro" guarda o texto digitado.
                        if corpo.motivo_descarte == "outro" and corpo.motivo_texto:
                            corte["motivo_texto"] = corpo.motivo_texto.strip()
                if corpo.motivo_usuario is not None:
                    texto = corpo.motivo_usuario.strip()
                    if texto:
                        corte["motivo_usuario"] = texto
                    else:
                        corte.pop("motivo_usuario", None)

            # Passo 77: marcas do corte (um ou os dois tipos).
            if corpo.marcas is not None:
                invalidas = [m for m in corpo.marcas if m not in TIPOS_CORTE]
                if invalidas:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Marcas inválidas: {', '.join(invalidas)} "
                               f"(use {' ou '.join(TIPOS_CORTE)}).")
                if corpo.marcas:
                    corte["marcas"] = list(corpo.marcas)
                else:
                    corte.pop("marcas", None)

            # Passo 54: título, descrição e tags.
            campos_texto = any(valor is not None
                               for valor in (corpo.titulo, corpo.descricao, corpo.tags))
            if campos_texto:
                if corpo.titulo is not None:
                    corte["titulo"] = corpo.titulo.strip()
                if corpo.descricao is not None:
                    corte["descricao"] = corpo.descricao.strip()
                if corpo.tags is not None:
                    if isinstance(corpo.tags, str):
                        corte["tags"] = [t.strip() for t in corpo.tags.split(",")
                                         if t.strip()]
                    else:
                        corte["tags"] = [str(t).strip() for t in corpo.tags if str(t).strip()]
                corte["textos_editados"] = True

            salvar_json(caminho, cortes)

        # Passo 54: textos editados também vão para clipes/corte_XXX.txt.
        if campos_texto:
            from clipador import textos
            textos.salvar_txt(corte, pasta)
        return corte

    @app.post("/api/videos/{nome}/cortes", status_code=201)
    def criar_corte_manual(nome: str, corpo: CorpoManual):
        """Passo 66: corte que a IA perdeu — origem "manual", nota 10 e já
        aprovado (mesma forma do corte manual da revisão). Nada é renderizado
        aqui: a prévia toca o VOD original e só o Exportar gera arquivos."""
        video, pasta = _video_ou_404(nome)
        _garantir_leitura(nome)  # Passo 73: só de leitura enquanto processa.
        with _TRAVA:
            caminho = pasta / "cortes.json"
            cortes = ler_json(caminho) if caminho.exists() else []
            erro = _validar_tempos(corpo.inicio, corpo.fim,
                                   _duracao_video(video, pasta))
            if erro:
                raise HTTPException(status_code=422, detail=erro)
            proximo_id = max((c.get("id", 0) for c in cortes), default=0) + 1
            corte = {
                "id": proximo_id,
                "inicio": corpo.inicio,
                "fim": corpo.fim,
                "nota": 10,
                "motivo": corpo.motivo or "(manual)",
                "status": "aprovado",
                "origem": "manual",
                "arquivo": None,
                "titulo": None,
                "descricao": None,
                "tags": [],
                "avaliado_em": datetime.now().isoformat(),
            }
            cortes.append(corte)
            salvar_json(caminho, cortes)
        return corte

    @app.delete("/api/videos/{nome}/cortes/{corte_id}")
    def apagar_corte(nome: str, corte_id: int):
        """Passo 66: apaga o corte — só quando `origem` é "manual" (cortes da
        IA ficam no histórico mesmo quando descartados)."""
        _video, pasta = _video_ou_404(nome)
        _garantir_leitura(nome)  # Passo 73: só de leitura enquanto processa.
        with _TRAVA:
            cortes, caminho = _cortes_ou_404(pasta)
            corte = next((c for c in cortes if c.get("id") == corte_id), None)
            if corte is None:
                raise HTTPException(status_code=404,
                                    detail=f"Corte {corte_id} não encontrado.")
            if corte.get("origem") != "manual":
                raise HTTPException(
                    status_code=403,
                    detail="Só cortes manuais podem ser apagados.")
            cortes.remove(corte)
            salvar_json(caminho, cortes)
        return {"apagado": corte_id}

    @app.patch("/api/videos/{nome}/falas/{indice}")
    def editar_fala(nome: str, indice: int, corpo: CorpoFalas):
        """Passo 72: corrige o texto de uma fala (mesma regra de
        `salvar_texto` de `revisar.py`): se o texto mudou, as palavras do
        segmento são recriadas com o tempo distribuído proporcionalmente e
        `transcricao.json` é gravado."""
        video, pasta = _video_ou_404(nome)
        _garantir_leitura(nome)  # Passo 73: só de leitura enquanto processa.
        caminho = pasta / "transcricao.json"
        if not caminho.exists():
            raise HTTPException(status_code=404,
                                detail="Este vídeo ainda não tem transcrição.")
        with _TRAVA:
            transcricao = ler_json(caminho)
            segmentos = transcricao.get("segmentos", [])
            if not 0 <= indice < len(segmentos):
                raise HTTPException(
                    status_code=404,
                    detail=f"Índice {indice} fora da transcrição "
                           f"({len(segmentos)} falas).")
            seg = segmentos[indice]
            novo_texto = corpo.texto.strip()
            if novo_texto != seg["texto"].strip():
                seg["texto"] = novo_texto
                _redistribuir_palavras(seg)
                salvar_json(caminho, transcricao)
        return {"indice": indice, "segmento": seg}

    @app.post("/api/videos/{nome}/gerar-textos")
    def gerar_textos(nome: str, corte_id: int):
        """Passo 72: a IA preenche título, descrição e tags do corte e grava
        `clipes/corte_XXX.txt` (mesma regra de `gerar_textos` de
        `revisar.py`). Cortes manuais não têm texto gerado."""
        video, pasta = _video_ou_404(nome)
        _garantir_leitura(nome)  # Passo 73: só de leitura enquanto processa.
        cortes, caminho = _cortes_ou_404(pasta)
        corte = next((c for c in cortes if c.get("id") == corte_id), None)
        if corte is None:
            raise HTTPException(status_code=404,
                                detail=f"Corte {corte_id} não encontrado.")
        if corte.get("origem") == "manual":
            raise HTTPException(
                status_code=400,
                detail="Cortes manuais não têm texto para gerar. "
                       "Digite título, descrição e tags na mão.")
        caminho_transcricao = pasta / "transcricao.json"
        if not caminho_transcricao.exists():
            raise HTTPException(status_code=404,
                                detail="Este vídeo ainda não tem transcrição.")
        transcricao = ler_json(caminho_transcricao)
        with _TRAVA:
            from clipador import textos
            try:
                resposta = textos.gerar_para_corte(corte, transcricao)
            except ValueError as erro:
                raise HTTPException(status_code=400, detail=f"Textos não gerados: {erro}")
            except Exception as erro:  # Ollama fechado, modelo faltando etc.
                raise HTTPException(
                    status_code=502,
                    detail=f"Textos não gerados (o Ollama está aberto?): {erro}")
            corte["titulo"] = resposta.titulo
            corte["descricao"] = resposta.descricao
            corte["tags"] = list(resposta.tags)
            salvar_json(caminho, cortes)
            textos.salvar_txt(corte, pasta)
        return corte

    @app.post("/api/videos/{nome}/exportar", status_code=202)
    def exportar_video(nome: str):
        """Passo 74: exporta só os aprovados — corta o clipe, gera o vertical
        com legenda e o .txt em `saida/<nome>/prontos/`, num thread em segundo
        plano (a barra "3 de 12" vem do GET abaixo). Nada é renderizado antes
        disso: a prévia sempre toca o VOD original."""
        video, pasta = _video_ou_404(nome)
        with _TRAVA_EXPORTACOES:
            # Processando (Passo 73) ou exportando já → 409.
            _garantir_leitura(nome)
            estado = _EXPORTACOES.get(nome)
            if estado is not None and estado["rodando"]:
                raise HTTPException(
                    status_code=409,
                    detail="Este vídeo já está sendo exportado.")
            _EXPORTACOES[nome] = {"rodando": True, "total": 0, "feitos": 0,
                                  "erros": []}
        threading.Thread(
            target=_executar_exportacao,
            args=(nome, video, pasta),
            daemon=True,
        ).start()
        return {"exportando": True}

    @app.get("/api/videos/{nome}/exportar")
    def exportar_status(nome: str):
        """Passo 74: estado da exportação para a barra "3 de 12" —
        {rodando, total, feitos, erros} (valores zeros quando nunca exportou)."""
        _video_ou_404(nome)
        estado = _EXPORTACOES.get(nome)
        if estado is None:
            return {"rodando": False, "total": 0, "feitos": 0, "erros": []}
        return dict(estado)

    @app.post("/api/videos/{nome}/abrir-pasta")
    def abrir_pasta(nome: str):
        """Passo 74: abre `saida/<nome>/prontos/` no explorador de arquivos."""
        _video, pasta = _video_ou_404(nome)
        prontos = pasta / "prontos"
        prontos.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["explorer", str(prontos)])
        return {"ok": True}

    @app.post("/api/encerrar")
    def encerrar():
        """Passo 75: botão "Encerrar" — mata o `main.py` em andamento (com os
        ffmpeg filhos) e o próprio servidor. A morte acontece depois de um
        atraso curto para a página receber a resposta."""
        threading.Timer(_ATRASO_ENCERRAR, encerrar_servidor).start()
        return {"encerrado": True}

    return app


app = criar_app()


class _FiltroConnectionReset(logging.Filter):
    """Passo 83: no logger `asyncio`, descarta apenas registros que mencionam
    `ConnectionResetError` (o navegador fechando a conexão) — qualquer outro
    registro continua sendo logado normalmente."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            mensagem = record.getMessage()
        except Exception:  # mensagem com argumentos malformados
            mensagem = ""
        if "ConnectionResetError" in mensagem:
            return False
        if "ConnectionResetError" in (record.exc_text or ""):
            return False
        exc_info = record.exc_info
        if (exc_info is not None
                and isinstance(exc_info[0], type)
                and issubclass(exc_info[0], ConnectionResetError)):
            return False
        return True


def _instalar_filtro_asyncio() -> None:
    """Passo 83: instala o filtro no logger `asyncio` (idempotente)."""
    logger = logging.getLogger("asyncio")
    for existente in logger.filters:
        if isinstance(existente, _FiltroConnectionReset):
            return
    logger.addFilter(_FiltroConnectionReset())


def iniciar(porta: int = 8765) -> None:
    """Passo 66: sobe o servidor em 127.0.0.1 (nunca em outra interface).
    Passo 75: aceita a porta como parâmetro — `janela.py` passa uma porta
    livre encontrada no momento de abrir."""
    import uvicorn
    _instalar_filtro_asyncio()
    print(f"Clipador em http://127.0.0.1:{porta} — feche esta janela para parar.")
    uvicorn.run(app, host="127.0.0.1", port=porta)


if __name__ == "__main__":
    iniciar()