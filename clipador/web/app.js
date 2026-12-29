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
};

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
carregarVideos();