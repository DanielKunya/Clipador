"""Passo 66: servidor local (FastAPI) da interface nova. Sobe só em
127.0.0.1 e expõe os vídeos de `videos/`, os cortes e a transcrição de cada
um. A lógica de decisão é a mesma da revisão Gradio (`revisar.py`):
mudar os tempos grava `inicio_ia`/`fim_ia` + `ajustado_manualmente` na
primeira mudança (tolerância de 0.05 s); mudar textos marca
`textos_editados` e grava `clipes/corte_XXX.txt`; o corte manual tem
origem "manual", nota 10 e status "aprovado"; DELETE só apaga corte manual.
Não muda a lógica do pipeline — só lê e grava os mesmos JSON."""

import subprocess
import threading
from datetime import datetime
from pathlib import Path

import main
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from clipador.util import duracao, ler_json, ler_progresso, pasta_do_video, salvar_json

# Passo 66: um pedido por vez (escrita em cortes.json nunca concorre).
_TRAVA = threading.Lock()

# Passo 44 (mesma tolerância de `revisar.py`): só mudou de verdade se a
# diferença passar disso. Os tempos da tela vêm arredondados.
TOLERANCIA_TEMPO = 0.05

# Passo 66: limites de duração de um clipe (em segundos), válidos para o
# corte manual e para ajustar os tempos de um corte existente.
CLIPES_MINIMO = 3.0
CLIPES_MAXIMO = 180.0

# Passo 29 (mesmos motivos de `revisar.py`): registrados no
# `motivo_descarte` ao descartar.
MOTIVOS_DESCARTE = ["sem graça", "desinteressante", "começa tarde",
                    "termina cedo", "longo demais", "repetido", "outro"]

# Passo 50 (mesmos tipos de `revisar.py`): valores do radio "Tipo".
TIPOS_CORTE = ("engracado", "interessante")

# Passo 66: status possíveis em cortes.json.
STATUS_VALIDOS = ("pendente", "aprovado", "descartado")

PASTA_WEB = Path(__file__).resolve().parent / "web"


class CorpoPatch(BaseModel):
    """Passo 66: campos que o PATCH de um corte aceita (só os enviados)."""
    inicio: float | None = None
    fim: float | None = None
    status: str | None = None
    categoria: str | None = None
    titulo: str | None = None
    descricao: str | None = None
    tags: list[str] | str | None = None
    motivo_descarte: str | None = None
    motivo_texto: str | None = None


class CorpoManual(BaseModel):
    """Passo 66: corpo do POST de corte manual."""
    inicio: float
    fim: float
    motivo: str | None = None


def _video_ou_404(nome: str) -> tuple[Path, Path]:
    """Passo 66: `{nome}` só pode ser um arquivo que existe em `videos/`
    (sem caminho atravessando pastas). Devolve (caminho do vídeo, pasta de
    saída) ou levanta 404."""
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


def _mudou_tempos(corte: dict, inicio: float, fim: float) -> bool:
    """Passo 44 (mesma regra de `revisar.py`): os tempos mudaram de verdade
    (fora da tolerância)?"""
    return (abs(inicio - corte["inicio"]) > TOLERANCIA_TEMPO
            or abs(fim - corte["fim"]) > TOLERANCIA_TEMPO)


def criar_app() -> FastAPI:
    """Passo 66: monta o app FastAPI com as rotas da API."""
    app = FastAPI(title="Clipador")

    @app.get("/")
    def pagina():
        return FileResponse(PASTA_WEB / "index.html")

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

    @app.patch("/api/videos/{nome}/cortes/{corte_id}")
    def atualizar_corte(nome: str, corte_id: int, corpo: CorpoPatch):
        """Passo 66: muda os campos enviados do corte. Tempos seguem a regra
        da revisão (primeira mudança grava `inicio_ia`/`fim_ia` e marca
        `ajustado_manualmente`); status valida/categoria e motivos; textos
        marcam `textos_editados` e gravam o `corte_XXX.txt`."""
        video, pasta = _video_ou_404(nome)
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

            # Passo 29/51: status e campos de descarte.
            if corpo.status is not None:
                if corpo.status not in STATUS_VALIDOS:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Status inválido: {corpo.status} "
                               f"(use {' / '.join(STATUS_VALIDOS)}).")
                corte["status"] = corpo.status
                corte["avaliado_em"] = datetime.now().isoformat()
                if corpo.status == "aprovado":
                    # Passo 51: aprovar limpa os campos de descarte.
                    corte.pop("motivo_descarte", None)
                    corte.pop("motivo_texto", None)
                else:
                    if corpo.motivo_descarte is not None:
                        if corpo.motivo_descarte not in MOTIVOS_DESCARTE:
                            raise HTTPException(
                                status_code=422,
                                detail=f"Motivo inválido: {corpo.motivo_descarte}.")
                        corte["motivo_descarte"] = corpo.motivo_descarte
                        # Passo 51: "outro" guarda o texto digitado.
                        if corpo.motivo_descarte == "outro" and corpo.motivo_texto:
                            corte["motivo_texto"] = corpo.motivo_texto.strip()
                    elif "motivo_descarte" not in corte and corpo.status == "descartado":
                        raise HTTPException(
                            status_code=422,
                            detail="Descartar exige o motivo do descarte.")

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

    return app


app = criar_app()


def iniciar() -> None:
    """Passo 66: sobe o servidor em 127.0.0.1 (nunca em outra interface)."""
    import uvicorn
    print("Clipador em http://127.0.0.1:8765 — feche esta janela para parar.")
    uvicorn.run(app, host="127.0.0.1", port=8765)


if __name__ == "__main__":
    iniciar()