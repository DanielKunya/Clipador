"""Passos 8, 19, 20, 24, 29, 36, 37, 50, 51, 53, 54 e 55: tela de revisão completa
dos cortes com Gradio. Salva status e tempos em cortes.json na hora.
Passo 50: o radio "Tipo" (engraçado/interessante) vem preenchido com a
categoria da IA, e Aprovar salva o tipo escolhido.
Passo 51: quando o motivo do descarte é "outro", aparece a caixa "Qual
motivo?"; o texto digitado vai para `motivo_texto` e Aprovar remove os campos
de descarte.
Passo 53: o corte manual recusa fim além do vídeo e gera o clipe na hora — se
o clipe falhar, o corte não é adicionado.
Passo 54: campos Título/Descrição/Tags com botão Copiar; "Salvar publicação"
grava os textos e marca `textos_editados`; "Gerar textos" pede à IA (avisa se
o Ollama estiver fechado); ambos gravam `clipes/corte_XXX.txt`."""

import os
import re
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import gradio as gr

from clipador.cortar import cortar_um
from clipador.util import cli, duracao, ler_json, salvar_json

# Passo 29: motivos registrados no `motivo_descarte` ao descartar.
# Passo 50: "desinteressante" entrou (mantendo "sem graça").
MOTIVOS_DESCARTE = ["sem graça", "desinteressante", "começa tarde",
                    "termina cedo", "longo demais", "repetido", "outro"]

# Passo 50: tipos do radio "Tipo" — (rótulo, valor). O valor gravado em
# cortes.json é o segundo elemento ("engracado"/"interessante").
TIPOS_CORTE = [("Engraçado", "engracado"), ("Interessante", "interessante")]

# Passo 37: segundos de contexto antes e depois no botão
# "Assistir 10s antes e depois".
CONTEXTO_PREVIEW = 10.0

# Passo 37: JS instalado no carregamento da página para os atalhos de teclado
# A (aprovar) e D (descartar). Passo 43: os elem_ids ficam nos PRÓPRIOS botões
# visíveis "Aprovar" e "Descartar" (botão com visible=False não existe na
# página, então o atalho não clicava em nada). Ignora teclas digitadas em
# campos de texto.
ATALHOS_JS = """
() => {
  if (window.__clipadorAtalhos) return;
  window.__clipadorAtalhos = true;
  document.addEventListener("keydown", (ev) => {
    if (ev.ctrlKey || ev.altKey || ev.metaKey) return;
    const alvo = ev.target;
    const tag = alvo ? alvo.tagName : "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT"
        || (alvo && alvo.isContentEditable)) return;
    const chave = (ev.key || "").toLowerCase();
    if (chave === "a") {
      const b = document.getElementById("atalho-aprovar");
      if (b) b.click();
    } else if (chave === "d") {
      const b = document.getElementById("atalho-descartar");
      if (b) b.click();
    }
  });
}
"""

# Passo 54: botão "Copiar" leva título, descrição e tags para a área de
# transferência do navegador, prontos para colar na plataforma de publicação.
COPIAR_JS = """
() => {
  if (window.__clipadorCopiar) return;
  window.__clipadorCopiar = true;
  const copiar = document.getElementById("copiar-publicacao");
  if (!copiar) return;
  const valor = (id) => {
    const el = document.getElementById(id);
    if (!el) return "";
    const campo = el.matches("input, textarea")
        ? el : el.querySelector("input, textarea");
    return campo ? campo.value : "";
  };
  copiar.addEventListener("click", () => {
    const texto = [valor("campo-titulo"), valor("campo-descricao"),
                   valor("campo-tags")].filter(Boolean).join("\\n\\n");
    navigator.clipboard.writeText(texto);
  });
}
"""

# Passo 36: linha de fala no formato "[1.5s -> 3.0s] texto".
LINHA_FALA = re.compile(r"^\[(\d+(?:\.\d+)?)s\s*->\s*(\d+(?:\.\d+)?)s\]\s?(.*)$")

# Passo 44: tolerância na comparação de tempos do "Refazer clipe" — só mudou
# se `abs(novo - antigo) > 0.05` (o arredondamento da tela não conta ajuste).
TOLERANCIA_TEMPO = 0.05

# Passo 44: erros que contam como "clipe não gerado" (ffmpeg falhou, não
# existe, disco cheio etc.).
_ERROS_CORTE = (TypeError, ValueError, OSError, RuntimeError,
                subprocess.CalledProcessError)


def _mudou_tempos(corte: dict, inicio: float, fim: float) -> bool:
    """Passo 44: os tempos mudaram de verdade (fora da tolerância)?"""
    return (abs(inicio - corte["inicio"]) > TOLERANCIA_TEMPO
            or abs(fim - corte["fim"]) > TOLERANCIA_TEMPO)


def _segmentos_do_corte(corte: dict, transcricao: dict) -> list[dict]:
    """Passo 36: segmentos que o trecho cobre, na ordem da transcrição. Usado
    pelas falas exibidas e pela correção de texto."""
    return [seg for seg in transcricao.get("segmentos", [])
            if seg["fim"] > corte["inicio"] and seg["inicio"] < corte["fim"]]


def _parsear_linha(linha: str):
    """Passo 36: lê uma linha "[1.5s -> 3.0s] texto" e devolve
    (inicio, fim, texto) ou None se não estiver no formato."""
    m = LINHA_FALA.match(linha.strip())
    if not m:
        return None
    return float(m.group(1)), float(m.group(2)), m.group(3)


def _redistribuir_palavras(seg: dict) -> None:
    """Passo 36: recria as palavras do segmento a partir do texto corrigido,
    distribuindo o tempo do segmento proporcionalmente ao tamanho de cada
    palavra (com o espaço depois dela). Assim o destaque palavra a palavra das
    legendas continua funcionando depois da correção."""
    palavras = seg["texto"].strip().split()
    if not palavras:
        seg["palavras"] = []
        return
    duracao = max(0.0, seg["fim"] - seg["inicio"])
    pesos = [len(p) + 1 for p in palavras]
    total = sum(pesos)
    atual = seg["inicio"]
    novas = []
    for p, peso in zip(palavras, pesos):
        fim = min(atual + duracao * peso / total, seg["fim"])
        novas.append({"inicio": round(atual, 2), "fim": round(fim, 2),
                      "palavra": " " + p})
        atual = fim
    novas[-1]["fim"] = seg["fim"]
    seg["palavras"] = novas


def _rotulos(cortes: list[dict], indices: list[int]) -> list[tuple[str, int]]:
    """Passo 20: `id - título - duração - status`, com o índice real do corte
    como valor. Passo 37: `indices` diz quais cortes aparecem (filtro/ordem)."""
    return [
        (f"{cortes[i]['id']} - {cortes[i].get('titulo') or '(sem título)'}"
         f" - {cortes[i]['fim'] - cortes[i]['inicio']:.1f}s - {cortes[i]['status']}", i)
        for i in indices
    ]


def _indices_visiveis(cortes: list[dict], status, nota_minima, ordenar) -> list[int]:
    """Passo 37: filtra por status ("todos" mostra tudo) e nota mínima, e
    ordena pela nota (maior primeiro) quando pedido. Devolve os índices reais
    em `cortes`."""
    indices = [i for i, c in enumerate(cortes)
               if (status in (None, "todos") or c.get("status") == status)
               and (c.get("nota") or 0) >= (nota_minima or 0)]
    if ordenar:
        indices.sort(key=lambda i: cortes[i].get("nota") or 0, reverse=True)
    return indices


def _contador(cortes: list[dict]) -> str:
    """Passo 37: contador de pendentes para exibir na tela."""
    pendentes = sum(1 for c in cortes if c.get("status") == "pendente")
    return f"{pendentes} pendente(s) de {len(cortes)} corte(s)"


def _info(corte: dict) -> str:
    return f"Nota: {corte['nota']} — {corte['motivo']} (status: {corte['status']})"


def _falas(corte: dict, transcricao: dict) -> str:
    """Passo 20: falas do trecho com os tempos (segundos do vídeo). Passo 36:
    o texto pode ser corrigido aqui e salvo com "Salvar texto"."""
    linhas = [f"[{seg['inicio']:.1f}s -> {seg['fim']:.1f}s] {seg['texto'].strip()}"
              for seg in _segmentos_do_corte(corte, transcricao)]
    return "\n".join(linhas) if linhas else "(sem falas no trecho)"


def _miniatura(corte: dict, pasta: Path):
    """Passo 20: caminho da miniatura do corte, se ela existir."""
    caminho = pasta / "clipes" / f"corte_{corte['id']:03d}.jpg"
    return str(caminho) if caminho.exists() else None


def _video(corte: dict):
    arquivo = corte.get("arquivo")
    return arquivo if arquivo and Path(arquivo).exists() else None


def _validar_manual(inicio: float, fim: float, duracao_total: float) -> str | None:
    """Passo 53: valida os tempos de um corte manual antes de adicioná-lo.
    Devolve a mensagem de erro quando `fim` passa do fim do vídeo ou quando os
    tempos não satisfazem `0 <= Início < Fim`; `None` quando está tudo certo."""
    if not 0 <= inicio < fim:
        return (f"Manual: tempos inválidos "
                f"(início={inicio}, fim={fim}; precisa 0 <= Início < Fim).")
    if fim > duracao_total:
        return (f"Manual: fim={fim:.2f}s passa do fim do vídeo "
                f"({duracao_total:.2f}s).")
    return None


def _texto_publicacao(corte: dict) -> tuple[str, str, str]:
    """Passo 54: (título, descrição, tags) para os campos da tela; as tags
    viram um texto separado por vírgulas. Corte sem texto começa vazio."""
    return (corte.get("titulo") or "",
            corte.get("descricao") or "",
            ", ".join(corte.get("tags") or []))


def _corte_manual(proximo_id: int, inicio: float, fim: float, motivo: str) -> dict:
    """Passo 29: monta o corte que a IA perdeu. Origem "manual", já aprovado
    com nota 10 (quem mandou bem foi o usuário, não a IA)."""
    return {
        "id": proximo_id,
        "inicio": inicio,
        "fim": fim,
        "nota": 10,
        "motivo": motivo,
        "status": "aprovado",
        "origem": "manual",
        "arquivo": None,
        "titulo": None,
        "descricao": None,
        "tags": [],
        "avaliado_em": datetime.now().isoformat(),
    }


def _estados(cortes: list[dict], indice: int, transcricao: dict, pasta: Path,
             indices: list[int]):
    """Passos 20, 37, 51 e 54: devolve o estado da tela para o corte `indice`
    (índice real em `cortes`), incluindo o contador de pendentes. `indices` são
    os cortes visíveis no filtro; se o corte atual sair do filtro, o estado vai
    para o primeiro visível. Passo 51: o penúltimo e o anterior ao último limpam
    o dropdown de motivo e a caixa "Qual motivo?" após cada avaliação.
    Passo 54: os três últimos valores são os campos de publicação (título,
    descrição e tags), que vêm do próprio corte."""
    indice = int(indice)
    if not indices:
        return (
            gr.Dropdown(choices=[], value=None, label="Cortes"),
            None, None, "(nenhum corte com esse filtro)", None,
            "(sem falas no trecho)",
            0, 0, _contador(cortes),
            None, "",
            # Passo 54: campos de publicação vazios quando não há corte.
            "", "", "",
        )
    if indice not in indices:
        indice = indices[0]
    corte = cortes[indice]
    titulo_pub, descricao_pub, tags_pub = _texto_publicacao(corte)
    return (
        gr.Dropdown(choices=_rotulos(cortes, indices), value=indice, label="Cortes"),
        _miniatura(corte, pasta),
        _video(corte),
        _info(corte),
        # Passo 50: o radio "Tipo" vem com a categoria da IA (cortes antigos
        # sem categoria começam em "engracado").
        corte.get("categoria", "engracado"),
        _falas(corte, transcricao),
        corte["inicio"],
        corte["fim"],
        _contador(cortes),
        # Passo 51: após cada avaliação, o motivo e a caixa "Qual motivo?"
        # voltam ao vazio.
        None, "",
        # Passo 54: título, descrição e tags do corte atual.
        titulo_pub, descricao_pub, tags_pub,
    )


def _proximo_pendente(cortes: list[dict], indice: int,
                      indices: list[int]) -> int:
    """Passo 20: próximo corte pendente depois de `indice` (volta ao começo se
    acabar). Passo 37: considera só os cortes visíveis no filtro."""
    if indice not in indices:
        return indice
    pos = indices.index(indice)
    for volta in range(1, len(indices) + 1):
        i = indices[(pos + volta) % len(indices)]
        if cortes[i]["status"] == "pendente":
            return i
    return indice


def executar(video: Path, pasta: Path) -> None:
    caminho = pasta / "cortes.json"
    cortes = ler_json(caminho)
    if not cortes:
        print("Nenhum corte para revisar.")
        return

    caminho_transcricao = pasta / "transcricao.json"
    transcricao = (ler_json(caminho_transcricao)
                   if caminho_transcricao.exists() else {"segmentos": []})

    # Passo 37: valores correntes dos filtros da tela. `filtrar` atualiza este
    # dicionário a cada mudança de filtro; os demais handlers leem daqui (via
    # `_visiveis`) para saber quais cortes estão visíveis ao avaliá-los.
    filtros_correntes = {"status": "todos", "nota": 0, "ordenar": False}

    def _visiveis() -> list[int]:
        """Passo 37: índices dos cortes visíveis conforme os filtros da tela
        (status, nota mínima e ordenação por nota)."""
        return _indices_visiveis(cortes, filtros_correntes["status"],
                                 filtros_correntes["nota"],
                                 filtros_correntes["ordenar"])

    def ao_trocar(indice):
        return _estados(cortes, indice, transcricao, pasta, _visiveis())

    def filtrar(status, nota_minima, ordenar):
        """Passo 37: aplica o filtro de status/nota e a ordenação, mostrando o
        primeiro corte visível. Passo 42: caixa de nota vazia conta como 0."""
        nota = 0 if nota_minima is None else nota_minima
        filtros_correntes.update(status=status, nota=nota, ordenar=ordenar)
        indices = _visiveis()
        return _estados(cortes, indices[0] if indices else 0,
                        transcricao, pasta, indices)

    def _avaliar(indice, status: str, motivo_descarte=None):
        corte = cortes[int(indice)]
        corte["status"] = status
        corte["avaliado_em"] = datetime.now().isoformat()
        if motivo_descarte is not None:
            # Passo 29: grava por que o corte foi descartado.
            corte["motivo_descarte"] = motivo_descarte
        salvar_json(caminho, cortes)
        # Passo 20: depois de avaliar, vai ao próximo pendente.
        # Passo 37: o próximo pendente é procurado entre os visíveis no filtro.
        indices = _visiveis()
        proximo = _proximo_pendente(cortes, int(indice), indices)
        return _estados(cortes, proximo, transcricao, pasta, indices)

    def aprovar(indice, tipo):
        # Passo 50: o radio "Tipo" salva a categoria escolhida na revisão.
        corte = cortes[int(indice)]
        if tipo:
            corte["categoria"] = tipo
        # Passo 51: ao aprovar, remove os campos de descarte.
        corte.pop("motivo_descarte", None)
        corte.pop("motivo_texto", None)
        return _avaliar(indice, "aprovado")

    def descartar(indice, motivo, motivo_texto=""):
        # Passo 29: o motivo vem do dropdown "Motivo do descarte".
        # Passo 51: quando o motivo é "outro", o texto digitado na caixa
        # "Qual motivo?" vai para `motivo_texto`, sem mudar `motivo_descarte`.
        texto = (motivo_texto or "").strip()
        if motivo == "outro" and texto:
            cortes[int(indice)]["motivo_texto"] = texto
        return _avaliar(indice, "descartado", motivo)

    def adicionar_manual(indice, inicio, fim, motivo):
        """Passo 29: adiciona um corte que a IA perdeu. Grava origem "manual",
        status "aprovado" e nota 10 em cortes.json na hora.
        Passo 53: recusa `fim` maior que a duração do vídeo e gera o clipe na
        hora com `cortar_um`; se o clipe falhar, o corte NÃO é adicionado."""
        indice = int(indice)
        try:
            inicio = float(inicio)
            fim = float(fim)
        except (TypeError, ValueError):
            gr.Warning("Manual: informe Início e Fim como números.")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        # Passo 53: recusa fim além do vídeo (e tempos fora de 0 <= Início < Fim).
        erro = _validar_manual(inicio, fim, duracao(video))
        if erro:
            gr.Warning(erro)
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        proximo_id = max((c["id"] for c in cortes), default=0) + 1
        corte = _corte_manual(proximo_id, inicio, fim, motivo or "(manual)")
        # Passo 53: gera o clipe ANTES de adicionar; se falhar, nada é gravado.
        try:
            cortar_um(video, pasta, corte)
        except _ERROS_CORTE as erro:
            gr.Warning(f"Clipe não gerado, corte manual não foi adicionado: {erro}")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        cortes.append(corte)
        salvar_json(caminho, cortes)
        gr.Info(f"Corte manual {proximo_id} adicionado: "
                f"{inicio:.2f}s até {fim:.2f}s.")
        return _estados(cortes, len(cortes) - 1, transcricao, pasta, _visiveis())

    def refazer(indice, inicio, fim):
        """Passo 20: aplica Início/Fim, refaz o clipe com cortar_um e atualiza a tela.
        Passo 24: trabalha numa cópia (`novo = dict(corte)`); só copia os valores novos
        para `corte` se `cortar_um` terminar sem erro. Passo 44: compara os tempos
        com tolerância de 0.05s — sem mudança real mantém os tempos originais e
        avisa, mas ainda gera o clipe se o arquivo não existir; na primeira mudança
        grava `inicio_ia`/`fim_ia` com os valores originais; captura também
        `OSError`/`RuntimeError`; refaz a miniatura e apaga o vertical velho."""
        indice = int(indice)
        corte = cortes[indice]
        try:
            novo_inicio = float(inicio)
            novo_fim = float(fim)
        except (TypeError, ValueError):
            gr.Warning("Informe Início e Fim como números.")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())

        mudou = _mudou_tempos(corte, novo_inicio, novo_fim)
        if not mudou:
            # Passo 44: sem ajuste real só vale a pena refazer se o arquivo
            # do clipe não existir (baixou o programa no meio do caminho etc.).
            arquivo = corte.get("arquivo")
            if arquivo and Path(arquivo).exists():
                gr.Warning("Os tempos não mudaram. Altere Início ou Fim.")
                return _estados(cortes, indice, transcricao, pasta, _visiveis())

        if mudou and "inicio_ia" not in corte:
            # Passo 44: primeira mudança de tempos — guarda os originais da IA.
            corte["inicio_ia"] = corte["inicio"]
            corte["fim_ia"] = corte["fim"]

        duracao_antes = corte["fim"] - corte["inicio"]
        novo = dict(corte)
        novo["inicio"] = novo_inicio if mudou else corte["inicio"]
        novo["fim"] = novo_fim if mudou else corte["fim"]
        try:
            cortar_um(video, pasta, novo)
        except _ERROS_CORTE as erro:
            gr.Warning(f"Clipe não gerado: {erro}")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        if mudou:
            corte["ajustado_manualmente"] = True
        corte.update(novo)
        salvar_json(caminho, cortes)

        # Passo 44: a miniatura e o vertical ficam velhos depois de um refazer.
        from clipador.miniatura import gerar_uma
        try:
            gerar_uma(video, pasta, corte)
        except _ERROS_CORTE as erro:
            gr.Warning(f"Miniatura não gerada: {erro}")
        vertical = pasta / "verticais" / f"corte_{corte['id']:03d}.mp4"
        if vertical.exists():
            vertical.unlink(missing_ok=True)
            gr.Warning("Clique em Gerar legendas para atualizar o vertical.")

        duracao_depois = corte["fim"] - corte["inicio"]
        gr.Info(f"Clipe do corte {corte['id']} gerado: "
                f"{novo['inicio']:.2f}s até {novo['fim']:.2f}s "
                f"(duração {duracao_antes:.1f}s → {duracao_depois:.1f}s).")
        return _estados(cortes, indice, transcricao, pasta, _visiveis())

    def salvar_texto(indice, texto_editado):
        """Passo 36: permite corrigir o texto das falas na tela de revisão
        antes de gerar as legendas. Cada linha "[Xs -> Ys] texto" volta para o
        segmento correspondente em transcricao.json; se o texto mudou, as
        palavras do segmento são recriadas com o tempo distribuído
        proporcionalmente ao tamanho."""
        indice = int(indice)
        corte = cortes[indice]
        segmentos = _segmentos_do_corte(corte, transcricao)
        if not segmentos:
            gr.Warning("Sem falas neste trecho para corrigir.")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        linhas = [l for l in texto_editado.splitlines() if l.strip()]
        if len(linhas) != len(segmentos):
            gr.Warning(f"Esperava {len(segmentos)} linha(s) de fala "
                       f"(uma por segmento), recebi {len(linhas)}.")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        alterados = 0
        for seg, linha in zip(segmentos, linhas):
            parse = _parsear_linha(linha)
            if parse is None:
                gr.Warning(f"Linha fora do formato [Xs -> Ys] texto: {linha!r}")
                return _estados(cortes, indice, transcricao, pasta, _visiveis())
            novo_texto = parse[2]
            if novo_texto != seg["texto"].strip():
                seg["texto"] = novo_texto
                _redistribuir_palavras(seg)
                alterados += 1
        if alterados:
            salvar_json(caminho_transcricao, transcricao)
            # Passo 45: mensagem clara de que a correção vale para as legendas.
            gr.Info("Salvo. Clique em Gerar legendas para aplicar.")
        else:
            gr.Info("Você não alterou o texto.")
        return _estados(cortes, indice, transcricao, pasta, _visiveis())

    def assistir(indice):
        """Passo 37: assistir o trecho com CONTEXTO_PREVIEW segundos de vídeo
        antes e depois. Corta uma prévia temporária com ffmpeg (reencode rápido,
        não toca em cortes.json nem nos clipes originais) e mostra no player de
        prévia."""
        corte = cortes[int(indice)]
        inicio = max(0.0, corte["inicio"] - CONTEXTO_PREVIEW)
        try:
            dur = duracao(video)
        except (subprocess.CalledProcessError, OSError, ValueError):
            dur = corte["fim"] + CONTEXTO_PREVIEW
        fim = min(dur, corte["fim"] + CONTEXTO_PREVIEW)
        caminho = Path(tempfile.gettempdir()) / f"clipador_preview_{corte['id']:03d}.mp4"
        cmd = ["ffmpeg", "-y", "-ss", f"{inicio:.2f}", "-i", str(video),
               "-t", f"{fim - inicio:.2f}",
               "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac",
               str(caminho)]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
        except (subprocess.CalledProcessError, OSError) as erro:
            gr.Warning(f"Prévia não gerada: {erro}")
            return gr.update()
        gr.Info(f"Prévia com contexto: {inicio:.1f}s até {fim:.1f}s.")
        return str(caminho)

    def salvar_publicacao(indice, titulo, descricao, tags):
        """Passo 54: salva título, descrição e tags do corte atual em
        cortes.json, marca `textos_editados` (textos.py não sobrescreve mais)
        e grava `clipes/corte_XXX.txt` pronto para publicar."""
        corte = cortes[int(indice)]
        corte["titulo"] = (titulo or "").strip()
        corte["descricao"] = (descricao or "").strip()
        corte["tags"] = [t.strip() for t in (tags or "").split(",") if t.strip()]
        corte["textos_editados"] = True
        salvar_json(caminho, cortes)
        from clipador import textos
        caminho_txt = textos.salvar_txt(corte, pasta)
        gr.Info(f"Publicação salva: {caminho_txt.name} gravado em clipes/.")
        return _estados(cortes, indice, transcricao, pasta, _visiveis())

    def gerar_textos(indice):
        """Passo 54: a IA preenche título, descrição e tags do corte atual e
        grava o corte_XXX.txt. Cortes manuais não têm texto gerado — quem
        quiser, digita na mão. Se o Ollama estiver fechado, avisa."""
        corte = cortes[int(indice)]
        if corte.get("origem") == "manual":
            gr.Warning("Cortes manuais não têm texto para gerar. "
                       "Digite título, descrição e tags na mão.")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        from clipador import textos
        try:
            resposta = textos.gerar_para_corte(corte, transcricao)
        except ValueError as erro:
            gr.Warning(f"Textos não gerados: {erro}")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        except Exception as erro:
            gr.Warning(f"Textos não gerados (o Ollama está aberto?): {erro}")
            return _estados(cortes, indice, transcricao, pasta, _visiveis())
        corte["titulo"] = resposta.titulo
        corte["descricao"] = resposta.descricao
        corte["tags"] = list(resposta.tags)
        salvar_json(caminho, cortes)
        caminho_txt = textos.salvar_txt(corte, pasta)
        gr.Info(f"Textos gerados: {caminho_txt.name} gravado em clipes/.")
        return _estados(cortes, indice, transcricao, pasta, _visiveis())

    def gerar_legendas():
        """Passo 20: chama o módulo existente de legendas. Passo 24: avisa o resultado."""
        from clipador import legendas
        try:
            legendas.executar(video, pasta)
        except Exception as erro:
            gr.Warning(f"Legendas não geradas: {erro}")
            return
        gr.Info("Legendas geradas.")

    def gerar_compilado():
        """Passo 20: chama o módulo existente de compilação. Passo 24: avisa o resultado."""
        from clipador import compilar
        try:
            compilar.executar(video, pasta)
        except Exception as erro:
            gr.Warning(f"Compilado não gerado: {erro}")
            return
        gr.Info("Compilado gerado.")

    def fechar_revisao():
        """Passo 55: fecha esta tela de revisão. O app percebe que o processo
        morreu e permite abrir a revisão de novo quando quiser."""
        gr.Info("Fechando a revisão...")
        threading.Timer(1.0, lambda: os._exit(0)).start()

    # Passo 37: estado inicial dos filtros (todos os cortes visíveis, sem
    # filtro de nota, sem ordenação).
    indices_iniciais = _indices_visiveis(cortes, "todos", 0, False)
    # Passo 54: textos de publicação do primeiro corte (cortes sem texto
    # começam com os campos vazios).
    titulo0, descricao0, tags0 = _texto_publicacao(cortes[0])

    with gr.Blocks() as demo:
        # Passo 37: filtro por status e nota + ordenação por nota + contador
        # de pendentes.
        with gr.Row():
            filtro_status = gr.Dropdown(
                choices=["todos", "pendente", "aprovado", "descartado"],
                value="todos", label="Filtrar por status")
            filtro_nota = gr.Number(value=0, minimum=0, maximum=10,
                                    label="Nota mínima", precision=0)
            ordenar_nota = gr.Checkbox(value=False, label="Ordenar por nota")
            contador = gr.Markdown(value=_contador(cortes))
        with gr.Row():
            with gr.Column():
                lista = gr.Dropdown(
                    choices=_rotulos(cortes, indices_iniciais),
                    value=indices_iniciais[0] if indices_iniciais else None,
                    label="Cortes")
                miniatura = gr.Image(value=_miniatura(cortes[0], pasta), label="Miniatura")
                player = gr.Video(value=_video(cortes[0]), label="Clipe")
                # Passo 37: prévia com 10s de contexto antes e depois do trecho.
                player_preview = gr.Video(value=None,
                                          label="Prévia (10s antes e depois)")
            with gr.Column():
                info = gr.Textbox(value=_info(cortes[0]), label="Nota e motivo")
                # Passo 50: tipo do corte, preenchido com a categoria da IA;
                # Aprovar salva o valor escolhido.
                campo_tipo = gr.Radio(
                    choices=TIPOS_CORTE,
                    value=cortes[0].get("categoria", "engracado"),
                    label="Tipo")
                falas = gr.Textbox(value=_falas(cortes[0], transcricao),
                                   # Passo 45: explica que a caixa serve para
                                   # corrigir palavras antes das legendas.
                                   label=("Falas: se alguma palavra saiu errada, "
                                          "corrija aqui. Não mude os tempos entre "
                                          "colchetes."),
                                   lines=8)
                with gr.Row():
                    campo_inicio = gr.Number(value=cortes[0]["inicio"], label="Início",
                                             precision=2)
                    campo_fim = gr.Number(value=cortes[0]["fim"], label="Fim", precision=2)
                # Passo 29: campos do corte manual (o que a IA deixou passar).
                with gr.Row():
                    campo_manual_inicio = gr.Number(value=None, label="Manual: Início",
                                                    precision=2)
                    campo_manual_fim = gr.Number(value=None, label="Manual: Fim",
                                                 precision=2)
                    campo_manual_motivo = gr.Textbox(value="", label="Manual: motivo")

                # Passo 54: textos prontos para publicar. "Salvar publicação"
                # grava em cortes.json (marcando textos_editados) e escreve
                # clipes/corte_XXX.txt; "Gerar textos" pede à IA.
                campo_titulo = gr.Textbox(value=titulo0, label="Título",
                                          elem_id="campo-titulo")
                campo_descricao = gr.Textbox(value=descricao0, label="Descrição",
                                             lines=2, elem_id="campo-descricao")
                campo_tags = gr.Textbox(value=tags0,
                                        label="Tags (separadas por vírgula)",
                                        elem_id="campo-tags")
                botao_copiar = gr.Button("Copiar", elem_id="copiar-publicacao")

        with gr.Row():
            # Passo 43: os elem_ids dos atalhos A/D ficam nos botões visíveis.
            botao_aprovar = gr.Button("Aprovar", elem_id="atalho-aprovar")
            # Passo 29: motivo exigido (ou escolhido) ao descartar.
            motivo_descarte = gr.Dropdown(choices=MOTIVOS_DESCARTE, value=None,
                                          label="Motivo do descarte")
            # Passo 51: caixa "Qual motivo?", visível só quando o motivo é
            # "outro"; o texto digitado é gravado em `motivo_texto`.
            campo_motivo_texto = gr.Textbox(value="", label="Qual motivo?",
                                            visible=False)
            botao_descartar = gr.Button("Descartar", elem_id="atalho-descartar")
            botao_refazer = gr.Button("Refazer clipe")
            botao_manual = gr.Button("Adicionar corte manual")
            # Passo 45: nome que explica a função do botão.
            botao_salvar_texto = gr.Button("Salvar correção da legenda")
            # Passo 54: textos de publicação do corte (IA ou digitação).
            botao_gerar_textos = gr.Button("Gerar textos")
            botao_salvar_publicacao = gr.Button("Salvar publicação")
            botao_legendas = gr.Button("Gerar legendas")
            botao_compilado = gr.Button("Gerar compilado")
            # Passo 37: assistir o trecho com 10s de contexto antes e depois.
            botao_preview = gr.Button("Assistir 10s antes e depois")
            # Passo 55: fecha esta tela de revisão sem precisar do terminal.
            botao_fechar = gr.Button("Fechar revisão")

        saidas = [lista, miniatura, player, info, campo_tipo, falas, campo_inicio,
                  campo_fim, contador, motivo_descarte, campo_motivo_texto,
                  # Passo 54: os campos de publicação também são atualizados
                  # em toda ação (o corte pode ter mudado de seleção).
                  campo_titulo, campo_descricao, campo_tags]

        lista.change(ao_trocar, inputs=lista, outputs=saidas)
        botao_aprovar.click(aprovar, inputs=[lista, campo_tipo], outputs=saidas)
        # Passo 51: a caixa "Qual motivo?" aparece só quando o motivo é "outro".
        motivo_descarte.change(
            lambda motivo: gr.update(visible=(motivo == "outro")),
            inputs=motivo_descarte, outputs=campo_motivo_texto)
        botao_descartar.click(descartar,
                              inputs=[lista, motivo_descarte, campo_motivo_texto],
                              outputs=saidas)
        botao_refazer.click(refazer, inputs=[lista, campo_inicio, campo_fim], outputs=saidas)
        botao_manual.click(adicionar_manual,
                           inputs=[lista, campo_manual_inicio, campo_manual_fim,
                                   campo_manual_motivo], outputs=saidas)
        # Passo 36: corrige o texto das falas antes de gerar as legendas.
        botao_salvar_texto.click(salvar_texto, inputs=[lista, falas], outputs=saidas)
        # Passo 54: a IA gera os textos de publicação; "Salvar publicação"
        # grava o que está nos campos e marca textos_editados.
        botao_gerar_textos.click(gerar_textos, inputs=lista, outputs=saidas)
        botao_salvar_publicacao.click(salvar_publicacao,
                                      inputs=[lista, campo_titulo, campo_descricao,
                                              campo_tags], outputs=saidas)
        botao_legendas.click(gerar_legendas, inputs=None, outputs=None)
        botao_compilado.click(gerar_compilado, inputs=None, outputs=None)
        # Passo 37: filtro por status/nota e ordenação por nota.
        filtros = [filtro_status, filtro_nota, ordenar_nota]
        for componente in filtros:
            componente.change(filtrar, inputs=filtros, outputs=saidas)
        # Passo 37: prévia com 10s de contexto antes e depois do trecho.
        botao_preview.click(assistir, inputs=lista, outputs=player_preview)
        # Passo 55: fecha a tela de revisão.
        botao_fechar.click(fechar_revisao, inputs=None, outputs=None)
        # Passo 37: atalhos A (aprovar) e D (descartar) do teclado; o JS em
        # demo.load clica nos botões visíveis, que carregam os elem_ids
        # #atalho-aprovar / #atalho-descartar (Passo 43).
        demo.load(None, js=ATALHOS_JS)
        # Passo 54: o botão "Copiar" leva os campos de publicação para a
        # área de transferência do navegador.
        demo.load(None, js=COPIAR_JS)

    demo.launch(inbrowser=True)  # sem share=True; Passo 42: abre o navegador


if __name__ == "__main__":
    cli(executar)
