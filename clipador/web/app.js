/* Passo 68: interface do Clipador — lista de vídeos, player e lista de
 * cortes com filtros. Regra do projeto: texto que vem do pipeline (títulos,
 * motivos, transcrição) entra na página SOMENTE com textContent; nenhum
 * HTML cru é montado a partir de dados. */
"use strict";

const api = async (caminho) => {
  const resposta = await fetch(caminho);
  if (!resposta.ok) throw new Error(`${caminho}: ${resposta.status}`);
  return resposta.json();
};

const estado = {
  videos: [],
  video: null,            // nome do vídeo selecionado (ex.: "teste.mp4")
  cortes: [],
  corteSelecionado: null, // objeto do corte clicado
  filtroStatus: "todos",  // todos | pendente | aprovado | descartado
  filtroTipo: "todos",    // todos | engracado | interessante
  ordem: "horario",       // horario | nota
  gruposLegendas: [],     // Passo 69: grupos prontos vindos do servidor
  janelaAmpliada: null,   // Passo 70/71: trecho que a linha ampliada mostra
};

// Passo 70: cores dos blocos da linha do tempo, iguais às --var do CSS.
const CORES_BLOCO = {
  pendente: "#9aa0a6",
  aprovado: "#4caf50",
  descartado: "#e53935",
};
const FOLGA_LINHA = 5; // segundos de folga de cada lado da linha ampliada.

const ROTULOS_STATUS = {
  pendente: "pendente",
  aprovado: "aprovado",
  descartado: "descartado",
};

/* --- helpers ---------------------------------------------------------- */

// Segundos vira "H:MM:SS" (ou "MM:SS" quando abaixo de uma hora).
function fmtTempo(segundos) {
  if (segundos == null || isNaN(segundos)) return "?";
  const s = Math.max(0, Math.round(segundos));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const resto = String(s % 60).padStart(2, "0");
  return (h ? h + ":" : "") + String(m).padStart(h ? 2 : 1, "0") + ":" + resto;
}

// Cria elemento com texto SEMPRE via textContent.
function el(tag, classe, texto) {
  const elemento = document.createElement(tag);
  if (classe) elemento.className = classe;
  if (texto != null) elemento.textContent = texto;
  return elemento;
}

const $ = (id) => document.getElementById(id);

/* --- coluna de vídeos -------------------------------------------------- */

async function carregarVideos() {
  const status = $("status-servidor");
  const lista = $("lista-videos");
  try {
    estado.videos = await api("/api/videos");
  } catch (erro) {
    status.textContent = "erro ao carregar vídeos: " + erro;
    return;
  }
  lista.textContent = "";
  if (!estado.videos.length) {
    status.textContent = "nenhum vídeo em videos/";
    return;
  }
  status.textContent = estado.videos.length + " vídeo(s) em videos/";
  for (const video of estado.videos) {
    const item = el("li");
    item.dataset.nome = video.nome;
    item.append(el("b", null, video.nome));
    const duracao = video.duracao ? fmtTempo(video.duracao) : "?";
    item.append(el("span", null,
      video.etapa + " · " + duracao + " · " + video.cortes + " corte(s)"));
    item.addEventListener("click", () => selecionarVideo(video.nome));
    lista.append(item);
  }
}

async function selecionarVideo(nome) {
  estado.video = nome;
  estado.corteSelecionado = null;
  for (const item of $("lista-videos").children) {
    item.classList.toggle("selecionado", item.dataset.nome === nome);
  }
  const video = estado.videos.find((v) => v.nome === nome);
  $("info-video").textContent = video
    ? nome + " · " + fmtTempo(video.duracao) + " · etapa: " + video.etapa
    : nome;
  // Passo 68: o player toca o VOD original (nada é renderizado antes do
  // Exportar); a rota /midia responde a Range, então dá para pular.
  const player = $("player");
  player.src = "/api/videos/" + encodeURIComponent(nome) + "/midia";
  player.load();
  try {
    estado.cortes = await api("/api/videos/" + encodeURIComponent(nome) + "/cortes");
  } catch (erro) {
    estado.cortes = [];
  }
  renderizarCortes();
  // Passo 69: grupos de legenda prontos (o servidor reaproveita _agrupar).
  try {
    estado.gruposLegendas = await api(
      "/api/videos/" + encodeURIComponent(nome) + "/legendas");
  } catch (erro) {
    estado.gruposLegendas = [];
  }
  desenharPrevia();
}

/* --- coluna de cortes -------------------------------------------------- */

function cortesVisiveis() {
  let lista = estado.cortes.slice();
  if (estado.filtroStatus !== "todos") {
    lista = lista.filter((c) => (c.status || "pendente") === estado.filtroStatus);
  }
  if (estado.filtroTipo !== "todos") {
    lista = lista.filter((c) => c.categoria === estado.filtroTipo);
  }
  if (estado.ordem === "nota") {
    lista.sort((a, b) => (b.nota || 0) - (a.nota || 0));
  } else {
    lista.sort((a, b) => a.inicio - b.inicio);
  }
  return lista;
}

function renderizarCortes() {
  const lista = $("lista-cortes");
  lista.textContent = "";
  const pendentes = estado.cortes.filter((c) => (c.status || "pendente") === "pendente");
  $("contador-pendentes").textContent =
    pendentes.length ? "(" + pendentes.length + " pendente" +
      (pendentes.length > 1 ? "s" : "") + ")" : "";

  for (const corte of cortesVisiveis()) {
    const status = corte.status || "pendente";
    const item = el("li", "estado-" + status);
    item.dataset.id = corte.id;
    if (estado.corteSelecionado && estado.corteSelecionado.id === corte.id) {
      item.classList.add("selecionado");
    }
    // Passo 68: título (ou motivo) — texto da IA entra só por textContent.
    const titulo = (corte.titulo && corte.titulo.trim()) || corte.motivo ||
      "(sem título)";
    item.append(el("span", "titulo", "#" + corte.id + " · " + titulo));
    const detalhe = fmtTempo(corte.inicio) + "–" + fmtTempo(corte.fim) +
      " · " + fmtTempo(corte.fim - corte.inicio) +
      " · nota " + (corte.nota != null ? corte.nota : "?") +
      " · " + (corte.categoria || "sem tipo");
    item.append(el("span", "detalhe", detalhe));
    item.append(el("span", "estado " + status, ROTULOS_STATUS[status] || status));
    item.addEventListener("click", () => selecionarCorte(corte));
    lista.append(item);
  }
  // Passo 70: a linha do tempo acompanha a lista (seleção e filtros).
  atualizarJanelaAmpliada();
  desenharLinhaDoTempo();
}

// Passo 68: clicar num item leva o player ao início do clipe; a reprodução
// para no fim dele (ver o timeupdate abaixo).
function selecionarCorte(corte) {
  estado.corteSelecionado = corte;
  const player = $("player");
  player.currentTime = corte.inicio;
  renderizarCortes();
}

/* --- player ------------------------------------------------------------ */

function configurarPlayer() {
  const player = $("player");
  player.addEventListener("timeupdate", () => {
    const corte = estado.corteSelecionado;
    if (!corte || player.paused) return;
    if (player.currentTime >= corte.fim) {
      player.pause();
    }
  });
}

/* --- Passo 69: prévia vertical no canvas ------------------------------ */
/* Desenha do MESMO <video> do player (nunca um segundo vídeo, para não ter
 * atraso entre os dois). Fundo: quadro ampliado e desfocado; frente: quadro
 * inteiro centralizado — as duas camadas do FILTRO_VERTICAL de legendas.py.
 * Legendas: mesmos grupos do servidor, maiúsculas, palavra atual em amarelo. */

let _previaDesenhando = false;

function iniciarPrevia() {
  const player = $("player");
  const laco = () => {
    desenharPrevia();
    if (!player.paused && !player.ended) {
      requestAnimationFrame(laco);
    } else {
      _previaDesenhando = false;
    }
  };
  player.addEventListener("play", () => {
    if (_previaDesenhando) return;
    _previaDesenhando = true;
    requestAnimationFrame(laco);
  });
  // Pular (Range) e carregar também precisam redesenhar um quadro.
  player.addEventListener("seeked", desenharPrevia);
  player.addEventListener("loadedmetadata", desenharPrevia);
  player.addEventListener("pause", desenharPrevia);
}

function desenharPrevia() {
  const canvas = $("previa");
  const ctx = canvas.getContext("2d");
  const player = $("player");
  const L = canvas.width;
  const A = canvas.height;
  ctx.filter = "none";
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, L, A);
  if (!player.videoWidth) return;

  // Fundo: cobre o canvas inteiro (amplia e recorta o excedente), desfocado.
  // Um pouco maior que o canvas para o desfoque não vazar nas bordas.
  const escalaFundo = 1.08 * Math.max(L / player.videoWidth,
                                      A / player.videoHeight);
  const wFundo = player.videoWidth * escalaFundo;
  const hFundo = player.videoHeight * escalaFundo;
  ctx.save();
  ctx.filter = "blur(18px)";
  ctx.drawImage(player, (L - wFundo) / 2, (A - hFundo) / 2, wFundo, hFundo);
  ctx.restore();

  // Frente: o quadro inteiro encaixado e centralizado (contain).
  const escalaFrente = Math.min(L / player.videoWidth, A / player.videoHeight);
  const wFrente = player.videoWidth * escalaFrente;
  const hFrente = player.videoHeight * escalaFrente;
  ctx.drawImage(player, (L - wFrente) / 2, (A - hFrente) / 2, wFrente, hFrente);

  desenharLegendas(ctx, L, A, player.currentTime);
}

function desenharLegendas(ctx, L, A, t) {
  // Grupo ativo: o tempo está entre a primeira e a última palavra do grupo
  // (entre grupos há pausa — fica sem legenda, como no ASS).
  let grupo = null;
  for (const g of estado.gruposLegendas) {
    if (t >= g[0].inicio - 0.05 && t <= g[g.length - 1].fim + 0.05) {
      grupo = g;
      break;
    }
  }
  if (!grupo) return;
  // Palavra atual: a última cujo início já passou (regra do destaque do ASS).
  let atual = 0;
  for (let k = 0; k < grupo.length; k++) {
    if (t >= grupo[k].inicio - 0.05) atual = k;
  }
  // Proporções do estilo "Padrao" do legendas.py: Arial 80 em 1080 de
  // largura, contorno 4, MarginV 350 a partir de baixo.
  const escala = L / 1080;
  ctx.font = Math.round(80 * escala) + "px Arial";
  ctx.textBaseline = "alphabetic";
  ctx.lineJoin = "round";
  ctx.lineWidth = 4 * escala;
  ctx.strokeStyle = "#000000";
  const margem = 60 * escala;
  const espaco = ctx.measureText(" ").width;
  // Quebra em linhas pela largura do canvas (os grupos já são curtos).
  const linhas = [];
  let linha = [];
  let largura = 0;
  for (let k = 0; k < grupo.length; k++) {
    const larg = ctx.measureText(grupo[k].palavra).width;
    if (linha.length && largura + espaco + larg > L - 2 * margem) {
      linhas.push(linha);
      linha = [];
      largura = 0;
    }
    linha.push({ indice: k, palavra: grupo[k].palavra, largura: larg });
    largura += (linha.length > 1 ? espaco : 0) + larg;
  }
  linhas.push(linha);
  const alturaLinha = Math.round(96 * escala);
  let y = A - 350 * escala - (linhas.length - 1) * alturaLinha;
  for (const ln of linhas) {
    const total = ln.reduce((s, p) => s + p.largura, 0)
      + espaco * (ln.length - 1);
    let x = (L - total) / 2;
    for (const p of ln) {
      ctx.strokeText(p.palavra, x, y);
      // Amarelo do COR_AMARELO do legendas.py (&H00FFFF& = RGB 255,255,0).
      ctx.fillStyle = p.indice === atual ? "#ffff00" : "#ffffff";
      ctx.fillText(p.palavra, x, y);
      x += p.largura + espaco;
    }
    y += alturaLinha;
  }
}

/* --- Passo 70: linha do tempo do VOD inteiro --------------------------- */
/* Canvas com todos os clipes como blocos coloridos pelo estado. Clicar num
 * bloco seleciona o clipe; clicar fora move o player. O retângulo claro marca
 * o trecho que a linha ampliada (Passo 71) está vendo. */

// Duração total do vídeo em exibição (player, lista de vídeos ou cortes).
function duracaoTotal() {
  const player = $("player");
  if (isFinite(player.duration) && player.duration > 0) return player.duration;
  const video = estado.videos.find((v) => v.nome === estado.video);
  if (video && video.duracao) return video.duracao;
  return estado.cortes.reduce((m, c) => Math.max(m, c.fim), 0);
}

// A janela ampliada acompanha o clipe selecionado, com FOLGA_LINHA de cada
// lado (no Passo 71 o zoom e o arrasto passam a mexer aqui também).
function atualizarJanelaAmpliada() {
  const corte = estado.corteSelecionado;
  const dur = duracaoTotal();
  if (!corte || !dur) {
    estado.janelaAmpliada = null;
    return;
  }
  estado.janelaAmpliada = {
    inicio: Math.max(0, corte.inicio - FOLGA_LINHA),
    fim: Math.min(dur, corte.fim + FOLGA_LINHA),
  };
}

function desenharLinhaDoTempo() {
  const canvas = $("timeline-vod");
  // O canvas segue o tamanho real do rodapé (cliques ficam em 1:1).
  const L = canvas.clientWidth;
  const A = canvas.clientHeight;
  if (!L || !A) return;
  if (canvas.width !== L || canvas.height !== A) {
    canvas.width = L;
    canvas.height = A;
  }
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#1e2126";
  ctx.fillRect(0, 0, L, A);
  const dur = duracaoTotal();
  if (!dur) return;
  const xDe = (t) => (t / dur) * L;

  // Um bloco por corte, colorido pelo estado; o selecionado ganha contorno.
  for (const corte of estado.cortes) {
    const status = corte.status || "pendente";
    const x = xDe(corte.inicio);
    const larg = Math.max(2, xDe(corte.fim) - x);
    ctx.fillStyle = CORES_BLOCO[status] || CORES_BLOCO.pendente;
    ctx.fillRect(x, 10, larg, A - 30);
    if (estado.corteSelecionado && estado.corteSelecionado.id === corte.id) {
      ctx.strokeStyle = "#ffd54f";
      ctx.lineWidth = 2;
      ctx.strokeRect(x + 1, 11, Math.max(1, larg - 2), A - 32);
    }
  }

  // Item 3: o retângulo do trecho que a linha ampliada está vendo.
  if (estado.janelaAmpliada) {
    const x = xDe(estado.janelaAmpliada.inicio);
    const larg = Math.max(2, xDe(estado.janelaAmpliada.fim) - x);
    ctx.strokeStyle = "#e8e8e8";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(x, 6, larg, A - 18);
  }

  // Cabeçote de reprodução.
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(xDe($("player").currentTime), 0);
  ctx.lineTo(xDe($("player").currentTime), A);
  ctx.stroke();
}

function configurarLinhaDoTempo() {
  const canvas = $("timeline-vod");
  canvas.addEventListener("click", (evento) => {
    const dur = duracaoTotal();
    if (!dur) return;
    const ret = canvas.getBoundingClientRect();
    const t = ((evento.clientX - ret.left) / ret.width) * dur;
    // Clicar num bloco seleciona o clipe (o último desenhado por cima).
    for (let k = estado.cortes.length - 1; k >= 0; k--) {
      const corte = estado.cortes[k];
      if (t >= corte.inicio && t <= corte.fim) {
        selecionarCorte(corte);
        return;
      }
    }
    // Clicar fora move o player até aquele momento.
    $("player").currentTime = Math.min(Math.max(0, t), dur);
  });
  // Redesenhar quando o tempo muda, o vídeo carrega ou a janela redimensiona.
  const player = $("player");
  player.addEventListener("timeupdate", desenharLinhaDoTempo);
  player.addEventListener("loadedmetadata", desenharLinhaDoTempo);
  player.addEventListener("durationchange", desenharLinhaDoTempo);
  window.addEventListener("resize", desenharLinhaDoTempo);
}

/* --- filtros ----------------------------------------------------------- */

function configurarFiltros() {
  $("filtro-status").addEventListener("change", (evento) => {
    estado.filtroStatus = evento.target.value;
    renderizarCortes();
  });
  $("filtro-tipo").addEventListener("change", (evento) => {
    estado.filtroTipo = evento.target.value;
    renderizarCortes();
  });
  $("ordem").addEventListener("change", (evento) => {
    estado.ordem = evento.target.value;
    renderizarCortes();
  });
}

/* --- início ------------------------------------------------------------ */

configurarPlayer();
configurarFiltros();
configurarLinhaDoTempo();
iniciarPrevia();
carregarVideos();