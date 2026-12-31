/* Passo 81: tela do editor.
   Lista de clipes à esquerda (nome + início/fim, borda cinza/verde/vermelha
   por estado), vídeo no meio, painel de decisão à direita (Engraçado /
   Interessante, Aprovar / Desaprovar, Motivo), falas anterior/atual/próxima
   acompanhando o vídeo (duplo clique corrige) e atalhos: espaço toca,
   A aprova, D desaprova, Ctrl+Z desfaz — todos ignorados ao digitar.
   Linha do tempo completa vem no Passo 82.
   Texto só via textContent ou value. */
"use strict";

/* Passo 81: vídeo em edição ({id, nome} ou null). */
let editorVideo = null;
/* Passo 81: cortes.json carregado (lista de dicts). */
let cortesEditor = [];
/* Passo 81: transcricao.json carregado ({duracao, segmentos}). */
let transcricaoEditor = { duracao: null, segmentos: [] };
/* Passo 81: índice do corte selecionado (-1 quando nenhum). */
let indiceSelecionado = -1;
/* Passo 81: pilha de desfazer — snapshots de cortes antes de cada mudança. */
const pilhaDesfazer = [];
/* Passo 81: valores gravados dos campos de texto (para salvar só mudanças). */
let textosGravados = { titulo: "", descricao: "", tags: "" };
/* Passo 81: fala em edição (índice ou -1) e elemento textarea usado. */
let falaEmEdicao = -1;
/* Passo 82: linha do tempo — janela de tempo mostrada ({inicio, fim} ou
   null para recalcular), arrasto de alça em curso e referências dos
   elementos já desenhados (para mover sem recriar as miniaturas). */
let janelaLinha = null;
let arrastoLinha = null;
let ltRefs = null;
let ultimaSolturaLinha = 0;
const LT_LARGURA_QUADRO = 80; /* px de cada miniatura de fundo. */
const LT_ENCAIXE = 0.3;       /* s: encaixe em pausa de fala (Alt desliga). */
const LT_LIMITE_MIN = 3;      /* s: duração mínima do clipe. */
const LT_LIMITE_MAX = 180;    /* s: duração máxima do clipe. */

/* ---------- utilidades ---------- */

/* Passo 81: segundos → "MM:SS" (ou "H:MM:SS" acima de uma hora). */
function formatarTempo(segundos) {
  const total = Math.max(0, Math.round(Number(segundos) || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const dois = function (n) { return String(n).padStart(2, "0"); };
  if (h > 0) {
    return h + ":" + dois(m) + ":" + dois(s);
  }
  return dois(m) + ":" + dois(s);
}

/* Passo 81: cópia simples de um corte para a pilha de desfazer. */
function instantaneoDoCorte(corte) {
  return JSON.parse(JSON.stringify(corte));
}

/* Passo 81: caminho base da API do vídeo em edição. */
function baseApiEditor() {
  return "/api/videos/" + encodeURIComponent(editorVideo.id);
}

/* Passo 81: marcações do corte — `marcas` da IA quando existir; senão a
   categoria antiga vira uma marca só. */
function marcasDoCorte(corte) {
  if (Array.isArray(corte.marcas) && corte.marcas.length > 0) {
    return corte.marcas.slice();
  }
  if (corte.categoria) {
    return [corte.categoria];
  }
  return [];
}

/* ---------- lista de clipes (coluna esquerda) ---------- */

/* Passo 81 item 2: um item por corte — "Clipe N" + início-fim; a borda é
   cinza (pendente), verde (aprovado) ou vermelha (descartado). */
function renderizarListaClipes() {
  const lista = document.getElementById("lista-clipes");
  if (!lista) {
    return;
  }
  lista.replaceChildren(); // limpa sem innerHTML
  cortesEditor.forEach(function (corte, indice) {
    const item = document.createElement("div");
    const status = corte.status || "pendente";
    item.className = "clipes-item clipes-" + status +
                     (indice === indiceSelecionado ? " selecionado" : "");
    const nome = document.createElement("div");
    nome.className = "clipes-nome";
    setTexto(nome, "Clipe " + corte.id);
    const tempo = document.createElement("div");
    tempo.className = "clipes-tempo";
    setTexto(tempo, formatarTempo(corte.inicio) + "-" +
                       formatarTempo(corte.fim));
    item.appendChild(nome);
    item.appendChild(tempo);
    item.addEventListener("click", function () {
      selecionarCorte(indice);
    });
    lista.appendChild(item);
  });
}

/* ---------- seleção e campos ---------- */

/* Passo 81: seleciona um corte — o vídeo vai para o início dele e os campos
   (título, descrição, tags, marcas, motivo) mostram o estado gravado. */
function selecionarCorte(indice) {
  if (indice < 0 || indice >= cortesEditor.length) {
    return;
  }
  indiceSelecionado = indice;
  renderizarListaClipes();
  const corte = cortesEditor[indice];
  const video = document.getElementById("video-editor");
  if (video) {
    try {
      video.currentTime = corte.inicio || 0;
    } catch (erro) { /* metadados ainda não carregados */ }
  }
  document.getElementById("campo-titulo").value = corte.titulo || "";
  document.getElementById("campo-descricao").value = corte.descricao || "";
  document.getElementById("campo-tags").value =
      (corte.tags || []).join(", ");
  textosGravados = {
    titulo: corte.titulo || "",
    descricao: corte.descricao || "",
    tags: (corte.tags || []).join(", "),
  };
  const marcas = marcasDoCorte(corte);
  document.getElementById("marca-engracado").checked =
      marcas.includes("engracado");
  document.getElementById("marca-interessante").checked =
      marcas.includes("interessante");
  document.getElementById("campo-motivo").value =
      corte.motivo_usuario || "";
  atualizarFalas();
  // Passo 82: a linha do tempo recalcula a janela em torno do novo clipe.
  janelaLinha = null;
  desenharLinhaDoTempo();
}

/* Passo 81: marcações marcadas agora nos checkboxes. */
function marcasMarcadas() {
  const marcas = [];
  if (document.getElementById("marca-engracado").checked) {
    marcas.push("engracado");
  }
  if (document.getElementById("marca-interessante").checked) {
    marcas.push("interessante");
  }
  return marcas;
}

/* Passo 81: salva campos de texto ao sair do campo (só se mudaram). */
function salvarTextosDoCorte() {
  if (indiceSelecionado < 0) {
    return;
  }
  const titulo = document.getElementById("campo-titulo").value.trim();
  const descricao = document.getElementById("campo-descricao").value.trim();
  const tags = document.getElementById("campo-tags").value.trim();
  if (titulo === textosGravados.titulo &&
      descricao === textosGravados.descricao &&
      tags === textosGravados.tags) {
    return;
  }
  fetch(baseApiEditor() + "/cortes/" + cortesEditor[indiceSelecionado].id, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ titulo: titulo, descricao: descricao, tags: tags }),
  })
    .then(function (resposta) { return resposta.json(); })
    .then(function (corte) {
      cortesEditor[indiceSelecionado] = corte;
      textosGravados = {
        titulo: corte.titulo || "",
        descricao: corte.descricao || "",
        tags: (corte.tags || []).join(", "),
      };
    })
    .catch(function () { /* servidor fora; mantém o que foi digitado */ });
}

/* ---------- aprovar / desaprovar ---------- */

/* Passo 81 item 4: salva status + marcas + motivo e vai ao próximo
   pendente (depois do atual, voltando do começo se não houver mais).
   Antes de mudar, guarda o corte na pilha de desfazer. */
function decidirCorte(status) {
  if (indiceSelecionado < 0) {
    return;
  }
  const corte = cortesEditor[indiceSelecionado];
  pilhaDesfazer.push({
    indice: indiceSelecionado,
    corte: instantaneoDoCorte(corte),
  });
  const corpo = {
    status: status,
    marcas: marcasMarcadas(),
    motivo_usuario: document.getElementById("campo-motivo").value,
  };
  fetch(baseApiEditor() + "/cortes/" + corte.id, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  })
    .then(function (resposta) { return resposta.json(); })
    .then(function (atualizado) {
      cortesEditor[indiceSelecionado] = atualizado;
      renderizarListaClipes();
      irParaProximoPendente();
    })
    .catch(function () { /* servidor fora; nada muda */ });
}

/* Passo 81 item 4: o próximo pendente depois do atual (com volta ao
   começo); sem pendentes, fica onde está. */
function irParaProximoPendente() {
  const total = cortesEditor.length;
  for (let passo = 1; passo <= total; passo += 1) {
    const indice = (indiceSelecionado + passo) % total;
    if ((cortesEditor[indice].status || "pendente") === "pendente") {
      selecionarCorte(indice);
      return;
    }
  }
  selecionarCorte(indiceSelecionado);
}

/* Passo 81 item 8: Ctrl+Z — desfaz a última decisão (status, marcas e
   motivo voltam ao estado gravado na pilha). */
function desfazerUltimaDecisao() {
  if (pilhaDesfazer.length === 0) {
    return;
  }
  const anterior = pilhaDesfazer.pop();
  const corpo = {
    status: anterior.corte.status || "pendente",
    marcas: marcasDoCorte(anterior.corte),
    motivo_usuario: anterior.corte.motivo_usuario || "",
  };
  fetch(baseApiEditor() + "/cortes/" + anterior.corte.id, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  })
    .then(function (resposta) { return resposta.json(); })
    .then(function (atualizado) {
      const indice = cortesEditor.findIndex(function (c) {
        return c.id === atualizado.id;
      });
      if (indice >= 0) {
        cortesEditor[indice] = atualizado;
      }
      renderizarListaClipes();
      selecionarCorte(indice >= 0 ? indice : indiceSelecionado);
    })
    .catch(function () { /* servidor fora; nada muda */ });
}

/* ---------- falas (anterior / atual / próxima) ---------- */

/* Passo 81: índice da fala que cobre o tempo dado (a última que já
   começou; -1 antes da primeira). */
function indiceDaFalaNoTempo(segundos) {
  const segmentos = transcricaoEditor.segmentos;
  let indice = -1;
  for (let i = 0; i < segmentos.length; i += 1) {
    if (segmentos[i].inicio <= segundos) {
      indice = i;
    } else {
      break;
    }
  }
  return indice;
}

/* Passo 81 item 6: mostra a fala anterior, a atual (destacada) e a
   próxima; duplo clique em qualquer fala abre a correção de texto. */
function atualizarFalas() {
  const area = document.getElementById("area-falas");
  if (!area) {
    return;
  }
  const video = document.getElementById("video-editor");
  const segundos = video ? video.currentTime : 0;
  const atual = indiceDaFalaNoTempo(segundos);
  area.replaceChildren(); // limpa sem innerHTML
  const vizinhas = [
    { indice: atual - 1, classe: "fala-anterior" },
    { indice: atual, classe: "fala-atual" },
    { indice: atual + 1, classe: "fala-proxima" },
  ];
  for (const vizinha of vizinhas) {
    if (vizinha.indice < 0 ||
        vizinha.indice >= transcricaoEditor.segmentos.length) {
      continue;
    }
    area.appendChild(criarLinhaDeFala(vizinha.indice, vizinha.classe));
  }
}

/* Passo 81: uma linha de fala (texto + tempo; duplo clique corrige). */
function criarLinhaDeFala(indice, classe) {
  const segmento = transcricaoEditor.segmentos[indice];
  const linha = document.createElement("div");
  linha.className = "fala " + classe + " fala-editavel";
  linha.dataset.indice = String(indice);
  if (indice === falaEmEdicao) {
    const campo = document.createElement("textarea");
    campo.className = "fala-correcao";
    campo.value = segmento.texto || "";
    campo.addEventListener("blur", function () {
      salvarCorrecaoDeFala(indice, campo.value);
    });
    campo.addEventListener("keydown", function (evento) {
      if (evento.key === "Enter" && !evento.shiftKey) {
        evento.preventDefault();
        salvarCorrecaoDeFala(indice, campo.value);
      }
    });
    linha.replaceChildren(); // limpa sem innerHTML
    linha.appendChild(campo);
    falaEmEdicao = indice;
    setTimeout(function () { campo.focus(); campo.select(); }, 0);
    return linha;
  }
  const tempo = document.createElement("span");
  tempo.className = "fala-tempo";
  setTexto(tempo, formatarTempo(segmento.inicio));
  const texto = document.createElement("span");
  texto.className = "fala-texto";
  setTexto(texto, (segmento.texto || "").trim());
  linha.appendChild(tempo);
  linha.appendChild(texto);
  linha.addEventListener("dblclick", function () {
    if (falaEmEdicao === indice) {
      return; // já está em correção
    }
    falaEmEdicao = indice;
    atualizarFalas();
  });
  return linha;
}

/* Passo 81 item 6: grava a correção da fala (PATCH /falas/{indice}) e
   volta a mostrar o texto. */
function salvarCorrecaoDeFala(indice, texto) {
  falaEmEdicao = -1;
  const novoTexto = texto.trim();
  const atual = transcricaoEditor.segmentos[indice];
  if (!atual || novoTexto === (atual.texto || "").trim()) {
    atualizarFalas();
    return;
  }
  fetch(baseApiEditor() + "/falas/" + indice, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ texto: novoTexto }),
  })
    .then(function (resposta) { return resposta.json(); })
    .then(function (dados) {
      // A rota devolve {indice, segmento} com o texto já corrigido.
      if (dados && dados.segmento &&
          typeof dados.segmento.texto === "string") {
        transcricaoEditor.segmentos[indice].texto = dados.segmento.texto;
      }
    })
    .catch(function () { /* servidor fora; mantém o texto antigo */ })
    .then(function () { atualizarFalas(); });
}

/* ---------- linha do tempo (Passo 82) ---------- */

/* Passo 82: duração total conhecida (transcricao.json ou o próprio vídeo). */
function duracaoTotalLinha() {
  if (transcricaoEditor.duracao) {
    return transcricaoEditor.duracao;
  }
  const video = document.getElementById("video-editor");
  if (video && isFinite(video.duration) && video.duration > 0) {
    return video.duration;
  }
  return null;
}

/* Passo 82 item 2: a janela vai do `inicio - M` ao `fim + M`, com
   M = max(60, fim - inicio) — sempre há espaço para esticar. Encostada
   nas bordas do vídeo, a janela desliza para caber. */
function calcularJanelaLinha(corte) {
  const m = Math.max(60, corte.fim - corte.inicio);
  let inicio = corte.inicio - m;
  let fim = corte.fim + m;
  const dur = duracaoTotalLinha();
  if (inicio < 0) {
    fim -= inicio;
    inicio = 0;
  }
  if (dur != null && fim > dur) {
    inicio -= fim - dur;
    fim = dur;
    if (inicio < 0) {
      inicio = 0;
    }
  }
  return { inicio: inicio, fim: fim };
}

/* Passo 82 item 4: encaixa em pausa de fala (borda entre segmentos) até
   0,3 s; com Alt pressionado o encaixe fica desligado. */
function encaixarPausa(segundos, alt) {
  if (alt) {
    return segundos;
  }
  let melhor = segundos;
  let distancia = LT_ENCAIXE;
  for (const seg of transcricaoEditor.segmentos) {
    for (const borda of [seg.inicio, seg.fim]) {
      const d = Math.abs(borda - segundos);
      if (d <= distancia) {
        distancia = d;
        melhor = borda;
      }
    }
  }
  return melhor;
}

/* Passo 82: converte um segundo em porcentagem da largura da trilha. */
function pctSegundo(segundos) {
  const span = janelaLinha.fim - janelaLinha.inicio;
  return ((segundos - janelaLinha.inicio) / span) * 100;
}

/* Passo 82: converte um X de tela em segundos da janela. */
function xParaSegundosLinha(clientX) {
  const rect = ltRefs.trilha.getBoundingClientRect();
  const frac = (clientX - rect.left) / rect.width;
  return janelaLinha.inicio + frac * (janelaLinha.fim - janelaLinha.inicio);
}

/* Passo 82: converte um segundo em X relativo à trilha (px). */
function segundosParaX(segundos) {
  const rect = ltRefs.trilha.getBoundingClientRect();
  return (pctSegundo(segundos) / 100) * rect.width;
}

/* Passo 82: desenha a linha do tempo do clipe selecionado — fundo de
   miniaturas (quadros de 160px), região externa escurecida, o clipe
   claro com as alças `<` e `>` de 24px. */
function desenharLinhaDoTempo() {
  const lt = document.getElementById("linha-do-tempo");
  if (!lt) {
    return;
  }
  lt.replaceChildren(); // limpa sem innerHTML
  ltRefs = null;
  if (indiceSelecionado < 0 || indiceSelecionado >= cortesEditor.length) {
    return;
  }
  const corte = cortesEditor[indiceSelecionado];
  if (!janelaLinha) {
    janelaLinha = calcularJanelaLinha(corte);
  }
  const largura = lt.clientWidth || 0;
  if (largura <= 0 || janelaLinha.fim <= janelaLinha.inicio) {
    return;
  }
  const trilha = document.createElement("div");
  trilha.className = "lt-trilha";
  // Fundo de miniaturas: um quadro a cada LT_LARGURA_QUADRO pixels.
  const n = Math.max(1, Math.ceil(largura / LT_LARGURA_QUADRO));
  const passo = (janelaLinha.fim - janelaLinha.inicio) / n;
  for (let i = 0; i < n; i += 1) {
    const t = janelaLinha.inicio + (i + 0.5) * passo;
    const img = document.createElement("img");
    img.className = "lt-quadro";
    img.alt = "";
    img.draggable = false;
    img.src = baseApiEditor() + "/quadro?t=" + t.toFixed(1);
    img.style.left = (i * 100 / n) + "%";
    img.style.width = (100 / n) + "%";
    trilha.appendChild(img);
  }
  // Fora do clipe fica escurecido; o clipe fica claro.
  const escuroEsq = document.createElement("div");
  escuroEsq.className = "lt-escuro lt-escuro-esq";
  const escuroDir = document.createElement("div");
  escuroDir.className = "lt-escuro lt-escuro-dir";
  trilha.appendChild(escuroEsq);
  trilha.appendChild(escuroDir);
  // Caixa do clipe + alças de 24px.
  const caixa = document.createElement("div");
  caixa.className = "lt-clipe";
  const alcaIni = document.createElement("div");
  alcaIni.className = "lt-alca lt-alca-esq";
  alcaIni.textContent = "<";
  const alcaFim = document.createElement("div");
  alcaFim.className = "lt-alca lt-alca-dir";
  alcaFim.textContent = ">";
  caixa.appendChild(alcaIni);
  caixa.appendChild(alcaFim);
  trilha.appendChild(caixa);
  lt.appendChild(trilha);
  alcaIni.addEventListener("pointerdown", function (evento) {
    iniciarArrastoLinha(evento, "inicio");
  });
  alcaFim.addEventListener("pointerdown", function (evento) {
    iniciarArrastoLinha(evento, "fim");
  });
  // Passo 82 item 6: clicar na trilha move o vídeo.
  trilha.addEventListener("click", aoClicarNaLinha);
  ltRefs = { trilha: trilha, escuroEsq: escuroEsq, escuroDir: escuroDir,
             caixa: caixa };
  posicionarClipeNaLinha();
}

/* Passo 82: reposiciona escurecido, caixa e alças conforme os tempos
   atuais do corte (usado durante o arrasto — a janela não se move). */
function posicionarClipeNaLinha() {
  if (!ltRefs || !janelaLinha || indiceSelecionado < 0) {
    return;
  }
  const corte = cortesEditor[indiceSelecionado];
  const iniPct = pctSegundo(corte.inicio);
  const fimPct = pctSegundo(corte.fim);
  ltRefs.escuroEsq.style.width = iniPct + "%";
  ltRefs.escuroDir.style.left = fimPct + "%";
  ltRefs.escuroDir.style.width = Math.max(0, 100 - fimPct) + "%";
  ltRefs.caixa.style.left = iniPct + "%";
  ltRefs.caixa.style.width = Math.max(0, fimPct - iniPct) + "%";
}

/* Passo 82 item 4: começa o arrasto de uma alça (`inicio` ou `fim`). */
function iniciarArrastoLinha(evento, qual) {
  evento.preventDefault();
  evento.stopPropagation();
  if (indiceSelecionado < 0 || !ltRefs) {
    return;
  }
  arrastoLinha = { alca: qual };
  const aoMover = function (e) {
    moverArrastoLinha(e);
  };
  const aoSoltar = function () {
    document.removeEventListener("pointermove", aoMover);
    document.removeEventListener("pointerup", aoSoltar);
    soltarArrastoLinha();
  };
  document.addEventListener("pointermove", aoMover);
  document.addEventListener("pointerup", aoSoltar);
}

/* Passo 82 item 4: durante o arrasto, a alça muda início/fim (encaixando
   em pausa até 0,3 s, limites de 3 a 180 s) e o vídeo mostra o quadro
   daquele ponto; a janela NÃO se move. */
function moverArrastoLinha(evento) {
  if (!arrastoLinha || indiceSelecionado < 0 || !ltRefs) {
    return;
  }
  const corte = cortesEditor[indiceSelecionado];
  const t = encaixarPausa(xParaSegundosLinha(evento.clientX), evento.altKey);
  const dur = duracaoTotalLinha();
  if (arrastoLinha.alca === "inicio") {
    const minimo = Math.max(0, corte.fim - LT_LIMITE_MAX);
    const maximo = corte.fim - LT_LIMITE_MIN;
    corte.inicio = Math.min(Math.max(t, minimo), maximo);
  } else {
    const minimo = corte.inicio + LT_LIMITE_MIN;
    let maximo = corte.inicio + LT_LIMITE_MAX;
    if (dur != null) {
      maximo = Math.min(maximo, dur);
    }
    corte.fim = Math.min(Math.max(t, minimo), maximo);
  }
  // O vídeo mostra o quadro do ponto arrastado.
  const video = document.getElementById("video-editor");
  if (video) {
    try {
      video.currentTime = arrastoLinha.alca === "inicio"
          ? corte.inicio : corte.fim;
    } catch (erro) { /* metadados ainda não carregados */ }
  }
  posicionarClipeNaLinha();
}

/* Passo 82 item 5: ao soltar, salva os tempos; se a alça ficou a menos
   de 10% da beirada da janela, recentraliza (nova janela em torno do
   clipe). */
function soltarArrastoLinha() {
  if (!arrastoLinha || indiceSelecionado < 0) {
    arrastoLinha = null;
    return;
  }
  const alca = arrastoLinha.alca;
  arrastoLinha = null;
  ultimaSolturaLinha = Date.now();
  const corte = cortesEditor[indiceSelecionado];
  const inicio = Math.round(corte.inicio * 10) / 10;
  const fim = Math.round(corte.fim * 10) / 10;
  fetch(baseApiEditor() + "/cortes/" + corte.id, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ inicio: inicio, fim: fim }),
  })
    .then(function (resposta) { return resposta.json(); })
    .then(function (atualizado) {
      cortesEditor[indiceSelecionado] = atualizado;
      renderizarListaClipes();
      if (ltRefs) {
        const rect = ltRefs.trilha.getBoundingClientRect();
        const x = segundosParaX(alca === "inicio" ? atualizado.inicio
                                                  : atualizado.fim);
        if (x < rect.width * 0.1 || x > rect.width * 0.9) {
          janelaLinha = null; // recentraliza em torno do clipe
          desenharLinhaDoTempo();
        }
      }
    })
    .catch(function () { /* servidor fora; mantém o preview local */ });
}

/* Passo 82 item 6: clicar na trilha move o vídeo para aquele ponto
   (ignora cliques em alças e o clique que segue um arrasto). */
function aoClicarNaLinha(evento) {
  if (Date.now() - ultimaSolturaLinha < 250) {
    return;
  }
  if (evento.target && evento.target.closest &&
      evento.target.closest(".lt-alca")) {
    return;
  }
  const video = document.getElementById("video-editor");
  if (!video || !ltRefs) {
    return;
  }
  const t = Math.max(0, xParaSegundosLinha(evento.clientX));
  try {
    video.currentTime = t;
  } catch (erro) { /* metadados ainda não carregados */ }
}

/* Passo 82 item 6: a reprodução para no fim do clipe. */
function pararNoFimDoClipe() {
  if (indiceSelecionado < 0) {
    return;
  }
  const video = document.getElementById("video-editor");
  if (!video || video.paused) {
    return;
  }
  const corte = cortesEditor[indiceSelecionado];
  if (corte && video.currentTime >= corte.fim) {
    video.pause();
  }
}

/* ---------- atalhos ---------- */

/* Passo 81 item 8: espaço toca/pausa, A aprova, D desaprova, Ctrl+Z
   desfaz — todos ignorados quando o foco está num campo de texto. */
function aoDigitarAtalho(evento) {
  const alvo = evento.target;
  const tag = alvo ? alvo.tagName : "";
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" ||
      (alvo && alvo.isContentEditable)) {
    return; // digitando: atalhos não valem
  }
  const video = document.getElementById("video-editor");
  if (evento.code === "Space") {
    evento.preventDefault();
    if (video) {
      if (video.paused) {
        video.play();
      } else {
        video.pause();
      }
    }
    return;
  }
  if (evento.ctrlKey || evento.metaKey) {
    if (evento.key === "z" || evento.key === "Z") {
      evento.preventDefault();
      desfazerUltimaDecisao();
    }
    return;
  }
  if (evento.key === "a" || evento.key === "A") {
    decidirCorte("aprovado");
    return;
  }
  if (evento.key === "d" || evento.key === "D") {
    decidirCorte("descartado");
  }
}

/* ---------- Passo 84: Concluir (exportar aprovados) ---------- */

/* Temporizador da sondagem do exportar; `exportarRodando` trava o botão
   "Concluir" enquanto a exportação roda. */
let intervaloExportacao = null;
let exportarRodando = false;

/* Passo 84 item 1: conta aprovados e pendentes da lista atual. */
function contarDecisoes() {
  let aprovados = 0;
  let pendentes = 0;
  for (const corte of cortesEditor) {
    const status = corte.status || "pendente";
    if (status === "aprovado") {
      aprovados += 1;
    } else if (status === "pendente") {
      pendentes += 1;
    }
  }
  return { aprovados: aprovados, pendentes: pendentes };
}

/* Passo 84: desliga o botão "Concluir" enquanto exporta. */
function atualizarBotaoConcluir() {
  const botao = document.getElementById("btn-concluir");
  if (botao) {
    botao.disabled = exportarRodando;
  }
}

/* Passo 84 item 4: área de status — "3 de 12" + um erro por clipe, tudo
   via textContent (regra do projeto). */
function mostrarStatusExportar(texto, erros) {
  const status = document.getElementById("exportar-status");
  if (!status) {
    return;
  }
  status.textContent = "";
  const linha = document.createElement("div");
  setTexto(linha, texto);
  status.appendChild(linha);
  for (const erro of (erros || [])) {
    const item = document.createElement("div");
    item.className = "exportar-erro";
    setTexto(item, erro);
    status.appendChild(item);
  }
  status.hidden = false;
}

/* Passo 84 item 1: o "Concluir" pergunta quando há clipes sem decisão,
   avisa quando não há nenhum aprovado e senão dispara o exportar. */
function concluirExportacao() {
  if (exportarRodando) {
    return;
  }
  const decisoes = contarDecisoes();
  if (decisoes.pendentes > 0 &&
      !window.confirm(decisoes.pendentes +
          " clipes sem decisão não serão exportados. Continuar?")) {
    return;
  }
  if (decisoes.aprovados === 0) {
    mostrarStatusExportar("Nenhum clipe aprovado para exportar.", []);
    return;
  }
  const botaoPasta = document.getElementById("btn-abrir-pasta");
  if (botaoPasta) {
    botaoPasta.hidden = true;
  }
  fetch(baseApiEditor() + "/exportar", { method: "POST" })
    .then(function (resposta) {
      if (!resposta.ok) {
        return resposta.json().then(function (corpo) {
          throw new Error(corpo.detail || ("HTTP " + resposta.status));
        });
      }
      exportarRodando = true;
      atualizarBotaoConcluir();
      mostrarStatusExportar("Preparando…", []);
      consultarExportacao();
    })
    .catch(function (erro) {
      mostrarStatusExportar("Não foi possível começar a exportação: " +
          erro.message, []);
    });
}

/* Passo 84 item 4: sonda o estado do exportar (~1 s) — mostra "3 de 12"
   e os erros por clipe; quando termina, libera o botão e mostra
   "Abrir pasta". */
function consultarExportacao() {
  if (intervaloExportacao) {
    clearTimeout(intervaloExportacao);
    intervaloExportacao = null;
  }
  fetch(baseApiEditor() + "/exportar")
    .then(function (resposta) { return resposta.json(); })
    .then(function (estado) {
      const erros = Array.isArray(estado.erros) ? estado.erros : [];
      if (estado.rodando) {
        mostrarStatusExportar(estado.feitos + " de " + estado.total, erros);
        intervaloExportacao = setTimeout(consultarExportacao, 1000);
        return;
      }
      exportarRodando = false;
      atualizarBotaoConcluir();
      mostrarStatusExportar(
          estado.feitos + " de " + estado.total + " clipes exportados.",
          erros);
      const botaoPasta = document.getElementById("btn-abrir-pasta");
      if (botaoPasta) {
        botaoPasta.hidden = false;
      }
    })
    .catch(function () {
      /* Servidor fora: tenta de novo em 2 s. */
      intervaloExportacao = setTimeout(consultarExportacao, 2000);
    });
}

/* Passo 84: ao abrir o editor, retoma o progresso se a exportação já
   estiver rodando (ou mostra o resultado da última). */
function restaurarExportacao() {
  fetch(baseApiEditor() + "/exportar")
    .then(function (resposta) { return resposta.json(); })
    .then(function (estado) {
      const erros = Array.isArray(estado.erros) ? estado.erros : [];
      const botaoPasta = document.getElementById("btn-abrir-pasta");
      if (estado.rodando) {
        exportarRodando = true;
        atualizarBotaoConcluir();
        if (botaoPasta) {
          botaoPasta.hidden = true;
        }
        mostrarStatusExportar(estado.feitos + " de " + estado.total, erros);
        consultarExportacao();
      } else if (estado.total > 0) {
        if (botaoPasta) {
          botaoPasta.hidden = false;
        }
        mostrarStatusExportar(
            estado.feitos + " de " + estado.total + " clipes exportados.",
            erros);
      }
    })
    .catch(function () { /* sem servidor: nenhum status a mostrar. */ });
}

/* Passo 84 item 4: "Abrir pasta" abre `saida/<nome>/prontos/` no
   explorador de arquivos. */
function abrirPastaProntos() {
  fetch(baseApiEditor() + "/abrir-pasta", { method: "POST" })
    .catch(function () { /* o explorador falhou: nada mais a fazer. */ });
}

/* ---------- carregamento ---------- */

/* Passo 83: prepara o vídeo antes de carregar o `<video>` — quando o codec
   não é H.264/AAC em MP4 o servidor gera o `proxy.mp4` em segundo plano e
   a página mostra "Preparando o vídeo… X%"; quando fica pronto, carrega a
   mídia. `intervaloPreparacao` é o temporizador da nova tentativa. */
let intervaloPreparacao = null;

function prepararVideoEditor() {
  if (intervaloPreparacao) {
    clearTimeout(intervaloPreparacao);
    intervaloPreparacao = null;
  }
  fetch(baseApiEditor() + "/proxy")
    .then(function (resposta) { return resposta.json(); })
    .then(function (estado) {
      if (!estado.necessario || estado.pronto) {
        esconderAvisoVideo();
        carregarMidia();
        return;
      }
      mostrarAvisoVideo("Preparando o vídeo" +
          (estado.progresso == null ? "…" :
           "… " + Math.round(estado.progresso) + "%"));
      intervaloPreparacao = setTimeout(prepararVideoEditor, 1000);
    })
    .catch(function () {
      /* Servidor fora: tenta a mídia mesmo assim (o erro do `<video>`
         aparece na tela pelo listener abaixo). */
      carregarMidia();
    });
}

/* Passo 83: carrega a mídia no `<video>` — só quando a URL muda, para não
   recarregar o mesmo vídeo ao reabrir o editor. */
function carregarMidia() {
  const video = document.getElementById("video-editor");
  if (!video) {
    return;
  }
  const url = baseApiEditor() + "/midia";
  if (video.getAttribute("src") !== url) {
    video.setAttribute("src", url);
    video.load();
  }
}

/* Passo 83: mostra o aviso sobre o vídeo ("Preparando o vídeo… X%" ou o
   erro do `<video>`). */
function mostrarAvisoVideo(texto) {
  const aviso = document.getElementById("aviso-video");
  if (!aviso) {
    return;
  }
  setTexto(aviso, texto);
  aviso.hidden = false;
}

function esconderAvisoVideo() {
  const aviso = document.getElementById("aviso-video");
  if (aviso) {
    aviso.hidden = true;
  }
}

/* Passo 83: mensagem amigável para cada `MediaError` do `<video>`. */
function mensagemErroVideo(video) {
  const erro = video && video.error;
  if (!erro) {
    return "Não foi possível carregar o vídeo.";
  }
  if (erro.code === 1) {
    return "A reprodução do vídeo foi abortada.";
  }
  if (erro.code === 2) {
    return "Erro de rede ao carregar o vídeo.";
  }
  if (erro.code === 3) {
    return "Não foi possível decodificar o vídeo.";
  }
  return "Formato de vídeo não suportado pelo navegador.";
}

/* Passo 81: carrega cortes e transcrição do vídeo e monta a tela. */
function carregarEditor(dadosVideo) {
  editorVideo = dadosVideo;
  const titulo = document.getElementById("titulo-video");
  if (titulo) {
    setTexto(titulo, (dadosVideo && dadosVideo.nome) || "");
  }
  prepararVideoEditor();
  restaurarExportacao();
  pilhaDesfazer.length = 0;
  falaEmEdicao = -1;
  Promise.all([
    fetch(baseApiEditor() + "/cortes").then(function (r) { return r.json(); }),
    fetch(baseApiEditor() + "/transcricao")
        .then(function (r) { return r.json(); }),
  ])
    .then(function (resultados) {
      cortesEditor = Array.isArray(resultados[0]) ? resultados[0] : [];
      transcricaoEditor = resultados[1] ||
          { duracao: null, segmentos: [] };
      renderizarListaClipes();
      // Seleciona o primeiro pendente; sem pendentes, o primeiro da lista.
      let indice = 0;
      for (let i = 0; i < cortesEditor.length; i += 1) {
        if ((cortesEditor[i].status || "pendente") === "pendente") {
          indice = i;
          break;
        }
      }
      selecionarCorte(indice);
    })
    .catch(function () {
      cortesEditor = [];
      transcricaoEditor = { duracao: null, segmentos: [] };
      renderizarListaClipes();
    });
}

/* Passo 78/81: entrada da tela — chamado por processamento.js com
   {id, nome}. */
function abrirTelaEditor(dadosVideo) {
  mostrarTela("tela-editor");
  carregarEditor(dadosVideo);
}

/* Passo 81: liga os botões, campos e atalhos assim que a página abre. */
document.addEventListener("DOMContentLoaded", function () {
  const btnAprovar = document.getElementById("btn-aprovar");
  const btnDesaprovar = document.getElementById("btn-desaprovar");
  if (btnAprovar) {
    btnAprovar.addEventListener("click", function () {
      decidirCorte("aprovado");
    });
  }
  if (btnDesaprovar) {
    btnDesaprovar.addEventListener("click", function () {
      decidirCorte("descartado");
    });
  }
  // Passo 84: "Concluir" exporta os aprovados; "Abrir pasta" abre prontos/.
  const btnConcluir = document.getElementById("btn-concluir");
  if (btnConcluir) {
    btnConcluir.addEventListener("click", concluirExportacao);
  }
  const btnAbrirPasta = document.getElementById("btn-abrir-pasta");
  if (btnAbrirPasta) {
    btnAbrirPasta.addEventListener("click", abrirPastaProntos);
  }
  // Passo 81 item 5: título, descrição e tags salvam ao sair do campo.
  for (const id of ["campo-titulo", "campo-descricao", "campo-tags"]) {
    const campo = document.getElementById(id);
    if (campo) {
      campo.addEventListener("blur", salvarTextosDoCorte);
    }
  }
  const video = document.getElementById("video-editor");
  if (video) {
    // Passo 81 item 6: as falas acompanham o vídeo.
    // Passo 82 item 6: a reprodução para no fim do clipe.
    video.addEventListener("timeupdate", function () {
      atualizarFalas();
      pararNoFimDoClipe();
    });
    // Passo 83: erro do `<video>` aparece na tela, não só no console.
    video.addEventListener("error", function () {
      mostrarAvisoVideo(mensagemErroVideo(video));
    });
  }
  document.addEventListener("keydown", aoDigitarAtalho);
  // Passo 82: com a janela redimensionada, as miniaturas são rearranjadas.
  window.addEventListener("resize", function () {
    const tela = document.getElementById("tela-editor");
    if (tela && !tela.hidden) {
      desenharLinhaDoTempo();
    }
  });
});