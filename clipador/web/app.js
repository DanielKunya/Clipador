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
  pontosEncaixe: [],      // Passo 71: início/fim de cada fala (snap das bordas)
  janelaAmpliada: null,   // Passo 70/71: trecho que a linha ampliada mostra
  janelaId: null,         // Passo 71: clipe que centrou a janela (zoom persiste)
  eventos: [],            // Passo 71: marcas de RISADA/GRITO (eventos.json)
  picos: null,            // Passo 71: forma de onda (um pico a cada 0,1 s)
  novoClipe: false,       // Passo 71: modo "arrastar cria corte manual"
  arrasto: null,          // Passo 71: arrasto em andamento na linha ampliada
  desfazer: [],           // Passo 71: pilha de Ctrl+Z (tempos/estado)
  falas: [],              // Passo 72: segmentos da transcrição (falas)
  motivos: [],            // Passo 72: motivos de descarte (vêm do servidor)
  falaSelecionada: null,  // Passo 72: índice da fala clicada na lista
  processando: false,     // Passo 73: pipeline rodando (poll /processamento)
  exportando: false,      // Passo 74: exportação rodando (poll /exportar)
};

// Passo 70: cores dos blocos da linha do tempo, iguais às --var do CSS.
const CORES_BLOCO = {
  pendente: "#9aa0a6",
  aprovado: "#4caf50",
  descartado: "#e53935",
};
const FOLGA_LINHA = 5; // segundos de folga de cada lado da linha ampliada.

// Passo 71: mesmas regras de tempo do servidor (CLIPES_MINIMO/MAXIMO).
const CLIPES_MINIMO = 3;
const CLIPES_MAXIMO = 180;
const TOLERANCIA_ENCAIXE = 0.3; // borda encaixa em pausa de fala até aqui (s).
const ZONA_ALCA = 8;            // pixels de alcance das bordas/almofadas.
const PASO_ONDA = 0.1;          // segundos por pico da forma de onda (/onda).
const ZOOM_MINIMO = 2;          // janela ampliada mais estreita (s).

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

/* Passo 71: PATCH/POST com corpo JSON; devolve o JSON ou lança com o
 * `detail` do servidor (mensagens de validação já vêm em português). */
async function apiEnvio(caminho, metodo, corpo) {
  const resposta = await fetch(caminho, {
    method: metodo,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  });
  if (!resposta.ok) {
    let detalhe = "HTTP " + resposta.status;
    try {
      const json = await resposta.json();
      if (json && json.detail) detalhe = String(json.detail);
    } catch (e) { /* corpo não é JSON — mantém o status */ }
    throw new Error(detalhe);
  }
  return resposta.json();
}

// Mensagem passageira na barra da linha do tempo (some depois de 6 s).
function avisar(mensagem) {
  const aviso = $("aviso");
  aviso.textContent = mensagem || "";
  clearTimeout(avisar._temporizador);
  if (mensagem) {
    avisar._temporizador = setTimeout(() => { aviso.textContent = ""; }, 6000);
  }
}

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
  // Passo 71: pontos de encaixe das bordas = início/fim de cada fala.
  estado.pontosEncaixe = [];
  for (const grupo of estado.gruposLegendas) {
    for (const palavra of grupo) {
      estado.pontosEncaixe.push(palavra.inicio, palavra.fim);
    }
  }
  estado.pontosEncaixe.sort((a, b) => a - b);
  // Passo 71: marcas de RISADA/GRITO e forma de onda (sem audio.wav → null).
  try {
    estado.eventos = await api(
      "/api/videos/" + encodeURIComponent(nome) + "/eventos");
  } catch (erro) {
    estado.eventos = [];
  }
  try {
    estado.picos = await api("/api/videos/" + encodeURIComponent(nome) + "/onda");
  } catch (erro) {
    estado.picos = null;
  }
  // Passo 72: falas da transcrição (a mesma rota /transcricao do servidor).
  estado.falas = [];
  estado.falaSelecionada = null;
  try {
    const transcricao = await api(
      "/api/videos/" + encodeURIComponent(nome) + "/transcricao");
    estado.falas = transcricao.segmentos || [];
  } catch (erro) {
    estado.falas = [];
  }
  renderizarFalas();
  atualizarPaineis();
  estado.janelaId = null;
  estado.arrasto = null;
  estado.desfazer = [];
  estado.novoClipe = false;
  $("btn-novo-clipe").classList.remove("ativo");
  $("timeline-zoom").classList.remove("novo-clipe");
  $("aviso").textContent = "";
  desenharPrevia();
  // Passo 73: verifica se o pipeline já roda para este vídeo e liga o poll.
  atualizarBotaoProcessar();
  atualizarProcessamento();
  // Passo 74: o mesmo para uma exportação que já esteja em andamento
  // (estado limpo antes: o poll abaixo repõe se estiver rodando).
  estado.exportando = false;
  $("painel-exportacao").hidden = true;
  atualizarExportacao();
}

/* --- Passo 73: processar -------------------------------------------------- */

// O botão "Processar" só existe com um vídeo selecionado e nada rodando.
function atualizarBotaoProcessar() {
  $("btn-processar").disabled = !estado.video || estado.processando ||
    estado.exportando;
}

// Poll de 2 em 2 s enquanto o processamento roda (para quando termina).
function agendarPollProcessamento() {
  clearTimeout(agendarPollProcessamento._temporizador);
  agendarPollProcessamento._temporizador =
    setTimeout(atualizarProcessamento, 2000);
}

// Pergunta ao servidor /processamento e atualiza o painel; continua o poll
// enquanto `processando`. Quando termina com sucesso, recarrega a lista e o
// vídeo (o pipeline pode ter reescrito cortes.json/transcricao.json).
async function atualizarProcessamento() {
  if (!estado.video) {
    estado.processando = false;
    $("painel-processamento").hidden = true;
    $("log-processamento").textContent = "";
    return;
  }
  const nome = estado.video;
  let dados;
  try {
    dados = await api("/api/videos/" + encodeURIComponent(nome) +
                      "/processamento");
  } catch (erro) {
    return; // servidor fora do ar: mantém o último estado do painel
  }
  if (estado.video !== nome) return; // o usuário trocou de vídeo
  const estavaProcessando = estado.processando;
  estado.processando = dados.processando;
  $("painel-processamento").hidden = false;
  let texto;
  if (dados.processando) {
    texto = "Processando… etapa: " + dados.etapa;
  } else if (dados.codigo === 0) {
    texto = "Processamento concluído.";
  } else if (dados.aviso) {
    texto = dados.aviso;
  } else if (dados.codigo != null) {
    texto = "Processamento terminou com erro (código " + dados.codigo + ").";
  } else {
    texto = "Ainda não processado.";
  }
  $("texto-processamento").textContent = texto;
  $("log-processamento").textContent = (dados.linhas || []).join("\n");
  atualizarBotaoProcessar();
  atualizarPaineis();
  if (dados.processando) {
    agendarPollProcessamento();
  } else {
    clearTimeout(agendarPollProcessamento._temporizador);
    if (estavaProcessando && dados.codigo === 0) {
      // Pipeline reescreveu os dados: recarrega tudo deste vídeo.
      await carregarVideos();
      await selecionarVideo(nome);
    }
  }
}

// Clique em "Processar": dispara o pipeline em segundo plano e liga o poll.
async function processarVideo() {
  if (!estado.video || estado.processando) return;
  $("btn-processar").disabled = true;
  try {
    await apiEnvio("/api/videos/" + encodeURIComponent(estado.video) +
                   "/processar", "POST", {});
  } catch (erro) {
    avisar("Erro: " + erro.message);
    atualizarBotaoProcessar();
    return;
  }
  estado.processando = true;
  $("painel-processamento").hidden = false;
  $("texto-processamento").textContent = "Processando…";
  $("log-processamento").textContent = "";
  atualizarPaineis();
  agendarPollProcessamento();
}

/* --- Passo 74: exportar -------------------------------------------------- */

// O botão "Exportar" só existe com um vídeo selecionado, nada rodando e ao
// menos um corte aprovado (exportar sem aprovados não faz sentido).
function atualizarBotaoExportar() {
  const aprovados = estado.cortes.filter(
    (c) => (c.status || "pendente") === "aprovado");
  $("btn-exportar").disabled = !estado.video || estado.processando ||
    estado.exportando || !aprovados.length;
}

// Poll de 1 em 1 s enquanto a exportação roda (a barra "3 de 12" acompanha).
function agendarPollExportacao() {
  clearTimeout(agendarPollExportacao._temporizador);
  agendarPollExportacao._temporizador = setTimeout(atualizarExportacao, 1000);
}

// Pergunta ao servidor /exportar e atualiza o painel; continua o poll
// enquanto `rodando`. Quando termina nesta sessão da página, recarrega a
// lista e o vídeo (a exportação gravou `arquivo` dos clipes em cortes.json).
async function atualizarExportacao() {
  if (!estado.video) {
    estado.exportando = false;
    $("painel-exportacao").hidden = true;
    atualizarBotaoExportar();
    return;
  }
  const nome = estado.video;
  let dados;
  try {
    dados = await api("/api/videos/" + encodeURIComponent(nome) + "/exportar");
  } catch (erro) {
    return; // servidor fora do ar: mantém o último estado do painel
  }
  if (estado.video !== nome) return; // o usuário trocou de vídeo
  const estavaExportando = estado.exportando;
  estado.exportando = dados.rodando;
  // Só mostra o painel havendo o que relatar: rodando, terminado agora (nesta
  // sessão da página) ou com erros da última exportação.
  const mostrar = dados.rodando || estavaExportando ||
    (dados.erros || []).length > 0;
  $("painel-exportacao").hidden = !mostrar;
  if (mostrar) {
    if (dados.rodando) {
      $("texto-exportacao").textContent = "Exportando… " + dados.feitos +
        " de " + dados.total + " prontos";
    } else if (estavaExportando) {
      $("texto-exportacao").textContent = dados.total
        ? "Exportação concluída: " + dados.feitos + " de " + dados.total +
          " clipe(s)."
        : "Exportação concluída (nenhum corte aprovado).";
    } else {
      $("texto-exportacao").textContent = "Última exportação:";
    }
    const listaErros = $("erros-exportacao");
    listaErros.textContent = "";
    for (const erro of dados.erros || []) {
      const item = el("li");
      item.textContent = erro;
      listaErros.append(item);
    }
  }
  atualizarBotaoExportar();
  atualizarPaineis();
  if (dados.rodando) {
    agendarPollExportacao();
  } else {
    clearTimeout(agendarPollExportacao._temporizador);
    if (estavaExportando) {
      await carregarVideos();
      await selecionarVideo(nome);
    }
  }
}

// Clique em "Exportar aprovados": dispara a exportação em segundo plano e
// liga o poll da barra "3 de 12".
async function exportarVideo() {
  if (!estado.video || estado.processando || estado.exportando) return;
  try {
    await apiEnvio("/api/videos/" + encodeURIComponent(estado.video) +
                   "/exportar", "POST", {});
  } catch (erro) {
    avisar("Erro: " + erro.message);
    return;
  }
  estado.exportando = true;
  $("painel-exportacao").hidden = false;
  $("texto-exportacao").textContent = "Exportando…";
  $("erros-exportacao").textContent = "";
  atualizarPaineis();
  agendarPollExportacao();
}

// Clique em "Abrir pasta": o servidor abre `saida/<nome>/prontos/` no
// explorador de arquivos.
async function abrirPasta() {
  if (!estado.video) return;
  try {
    await apiEnvio("/api/videos/" + encodeURIComponent(estado.video) +
                   "/abrir-pasta", "POST", {});
  } catch (erro) {
    avisar("Erro: " + erro.message);
  }
}

/* Passo 75: clique em "Encerrar" (topo) — confirma e pede ao servidor para
 * matar a si mesmo e ao pipeline em andamento (os ffmpeg filhos vão junto).
 * Depois disso a página para de responder; na janela do Clipador ela fecha
 * junto com o processo. */
async function encerrarServidor() {
  const confirmado = window.confirm(
    "Encerrar o Clipador? O processamento em andamento será interrompido.");
  if (!confirmado) return;
  try {
    await apiEnvio("/api/encerrar", "POST", {});
    avisar("Encerrando…");
  } catch (erro) {
    // O servidor pode morrer antes de responder — também é o esperado.
    avisar("Encerrando…");
  }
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
  // Passo 70/71: as duas linhas acompanham a lista (seleção e filtros).
  atualizarJanelaAmpliada();
  desenharLinhaDoTempo();
  desenharZoom();
}

// Passo 68: clicar num item leva o player ao início do clipe; a reprodução
// para no fim dele (ver o timeupdate abaixo).
function selecionarCorte(corte) {
  estado.corteSelecionado = corte;
  estado.falaSelecionada = null;
  renderizarFalas();
  atualizarPaineis();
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
// lado. Passo 71: o zoom (roda do mouse) e o arrasto passam a mexer aqui
// também — a janela só é recentrada quando o clipe selecionado MUDA.
function atualizarJanelaAmpliada(forcar) {
  const corte = estado.corteSelecionado;
  if (!corte) {
    estado.janelaAmpliada = null;
    estado.janelaId = null;
    return;
  }
  if (!forcar && estado.janelaId === corte.id && estado.janelaAmpliada) return;
  estado.janelaId = corte.id;
  const dur = duracaoTotal();
  const fim = dur ? Math.min(dur, corte.fim + FOLGA_LINHA)
                  : corte.fim + FOLGA_LINHA;
  estado.janelaAmpliada = {
    inicio: Math.max(0, corte.inicio - FOLGA_LINHA),
    fim: fim,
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

/* --- Passo 71: linha ampliada com arrastar e esticar -------------------- */
/* O clipe selecionado com folga dos dois lados, a forma de onda (/onda), as
 * falas (grupos de legenda) e as marcas de RISADA/GRITO (eventos.json).
 * Arrastar a borda muda início ou fim; arrastar o meio move o clipe (o
 * player acompanha). A borda encaixa em pausas de fala até 0,3 s (Alt
 * desliga). A roda dá zoom. Só salva ao soltar. Ctrl+Z desfaz a última
 * alteração de tempo ou estado; "Voltar aos tempos da IA" restaura
 * inicio_ia/fim_ia. */

// Encaixa um tempo na pausa de fala mais próxima (até TOLERANCIA_ENCAIXE).
function encaixar(t, semEncaixe) {
  if (semEncaixe) return t;
  let melhor = t;
  let distancia = TOLERANCIA_ENCAIXE;
  for (const ponto of estado.pontosEncaixe) {
    const d = Math.abs(t - ponto);
    if (d <= distancia) { distancia = d; melhor = ponto; }
  }
  return melhor;
}

// Posição do mouse vira tempo, na janela ampliada atual.
function tempoDoMouse(canvas, evento) {
  const j = estado.janelaAmpliada;
  const ret = canvas.getBoundingClientRect();
  const frac = (evento.clientX - ret.left) / ret.width;
  return j.inicio + frac * (j.fim - j.inicio);
}

function desenharZoom() {
  const canvas = $("timeline-zoom");
  const L = canvas.clientWidth;
  const A = canvas.clientHeight;
  if (!L || !A) return;
  if (canvas.width !== L || canvas.height !== A) {
    canvas.width = L;
    canvas.height = A;
  }
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#14161a";
  ctx.fillRect(0, 0, L, A);
  const j = estado.janelaAmpliada;
  if (!j || j.fim <= j.inicio) {
    ctx.fillStyle = "#9aa0a6";
    ctx.font = "12px system-ui";
    ctx.textAlign = "center";
    ctx.fillText("Selecione um corte para editar os tempos aqui", L / 2, A / 2);
    ctx.textAlign = "start";
    return;
  }
  const xDe = (t) => ((t - j.inicio) / (j.fim - j.inicio)) * L;

  // Forma de onda: um traço vertical por pico (0,1 s cada), espelhado.
  if (estado.picos && estado.picos.length) {
    ctx.strokeStyle = "#3d434c";
    ctx.lineWidth = 1;
    ctx.beginPath();
    const meio = A * 0.42;
    const altMaxima = A * 0.3;
    for (let i = 0; i < estado.picos.length; i++) {
      const t = i * PASO_ONDA;
      if (t < j.inicio - PASO_ONDA || t > j.fim + PASO_ONDA) continue;
      const x = xDe(t);
      const h = Math.max(0.5, estado.picos[i] * altMaxima);
      ctx.moveTo(x, meio - h);
      ctx.lineTo(x, meio + h);
    }
    ctx.stroke();
  }

  // Falas: um bloquinho por palavra (grupos prontos do servidor).
  ctx.fillStyle = "#546e7a";
  for (const grupo of estado.gruposLegendas) {
    for (const palavra of grupo) {
      if (palavra.fim < j.inicio || palavra.inicio > j.fim) continue;
      const x = xDe(palavra.inicio);
      ctx.fillRect(x, A - 26, Math.max(1, xDe(palavra.fim) - x), 8);
    }
  }

  // Marcas de RISADA (laranja) e GRITO (roxo), com rótulo quando couber.
  for (const evento of estado.eventos) {
    if (evento.fim < j.inicio || evento.inicio > j.fim) continue;
    const x = xDe(Math.max(evento.inicio, j.inicio));
    const larg = Math.max(3, xDe(Math.min(evento.fim, j.fim)) - x);
    ctx.fillStyle = evento.tipo === "RISADA" ? "#ffa726" : "#ab47bc";
    ctx.fillRect(x, 4, larg, 13);
    if (larg > 46) {
      ctx.fillStyle = "#14161a";
      ctx.font = "10px system-ui";
      ctx.fillText(evento.tipo === "RISADA" ? "risada" : "grito", x + 4, 14);
    }
  }

  // Outros cortes dentro da janela, bem fraquinhos (contexto).
  for (const corte of estado.cortes) {
    if (estado.corteSelecionado && corte.id === estado.corteSelecionado.id) continue;
    if (corte.fim < j.inicio || corte.inicio > j.fim) continue;
    const x = xDe(Math.max(corte.inicio, j.inicio));
    ctx.fillStyle = "rgba(154,160,166,0.25)";
    ctx.fillRect(x, A - 14, Math.max(2, xDe(Math.min(corte.fim, j.fim)) - x), 6);
  }

  // O clipe selecionado: região destacada, contorno e alças amarelas.
  const corte = estado.corteSelecionado;
  if (corte) {
    const x = xDe(corte.inicio);
    const larg = Math.max(1, xDe(corte.fim) - x);
    ctx.fillStyle = "rgba(255,213,79,0.12)";
    ctx.fillRect(x, 0, larg, A);
    ctx.strokeStyle = "#ffd54f";
    ctx.lineWidth = 2;
    ctx.strokeRect(x + 1, 1, Math.max(1, larg - 2), A - 2);
    ctx.fillStyle = "#ffd54f";
    ctx.fillRect(x - 3, A * 0.3, 6, A * 0.4);
    ctx.fillRect(x + larg - 3, A * 0.3, 6, A * 0.4);
    ctx.font = "11px system-ui";
    ctx.fillText(fmtTempo(corte.inicio), Math.max(2, x + 5), 32);
    ctx.textAlign = "right";
    ctx.fillText(fmtTempo(corte.fim), Math.min(L - 2, x + larg - 5), 32);
    ctx.textAlign = "start";
  }

  // Região temporária do "Novo clipe" (arrasto numa área vazia).
  if (estado.arrasto && estado.arrasto.modo === "novo") {
    const x1 = Math.min(xDe(estado.arrasto.ancora), xDe(estado.arrasto.t));
    const x2 = Math.max(xDe(estado.arrasto.ancora), xDe(estado.arrasto.t));
    ctx.fillStyle = "rgba(76,175,80,0.25)";
    ctx.fillRect(x1, 0, x2 - x1, A);
    ctx.strokeStyle = "#4caf50";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(x1, 1, x2 - x1, A - 2);
  }

  // Cabeçote de reprodução, quando dentro da janela.
  const tp = $("player").currentTime;
  if (tp >= j.inicio && tp <= j.fim) {
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(xDe(tp), 0);
    ctx.lineTo(xDe(tp), A);
    ctx.stroke();
  }
}

/* --- Passo 71: interações da linha ampliada ---------------------------- */

// Caminho do endpoint de cortes do vídeo atual.
const caminhoCortes = () =>
  "/api/videos/" + encodeURIComponent(estado.video) + "/cortes";

// Arredonda para 2 casas (o servidor trabalha com segundos).
const arredondar = (v) => Math.round(v * 100) / 100;

// Salva os tempos do clipe (PATCH) e mantém o objeto local em dia.
async function salvarTempos(corte, inicio, fim) {
  await apiEnvio(caminhoCortes() + "/" + corte.id, "PATCH",
                 { inicio: inicio, fim: fim });
  corte.inicio = inicio;
  corte.fim = fim;
}

// Empurra uma ação para a pilha do Ctrl+Z.
function empurrarDesfazer(corte, antes, depois) {
  estado.desfazer.push({
    id: corte.id,
    campo: "tempos",
    antes: antes,
    depois: depois,
  });
}

// Ctrl+Z: desfaz a última mudança de tempo (volta e salva de novo).
async function desfazerUltimo() {
  const acao = estado.desfazer.pop();
  if (!acao) { avisar("Nada para desfazer."); return; }
  const corte = estado.cortes.find((c) => c.id === acao.id);
  if (!corte) return;
  try {
    await salvarTempos(corte, acao.antes.inicio, acao.antes.fim);
    renderizarCortes();
    avisar("Desfeito.");
  } catch (erro) {
    avisar("Erro ao desfazer: " + erro.message);
  }
}

// Fim do arrasto "Novo clipe": cria o corte manual no servidor.
async function criarCortePeloArrasto(arrasto) {
  let inicio = arredondar(Math.min(arrasto.ancora, arrasto.t));
  let fim = arredondar(Math.max(arrasto.ancora, arrasto.t));
  // Tenta encaixar as bordas em pausas de fala; se encolher demais, desiste
  // do encaixe.
  const iEncaixado = arredondar(encaixar(inicio, false));
  const fEncaixado = arredondar(encaixar(fim, false));
  if (fEncaixado - iEncaixado >= CLIPES_MINIMO) {
    inicio = iEncaixado;
    fim = fEncaixado;
  }
  if (fim - inicio < CLIPES_MINIMO) {
    avisar("O clipe precisa de pelo menos " + CLIPES_MINIMO + " segundos.");
    desenharZoom();
    return;
  }
  try {
    const novo = await apiEnvio(caminhoCortes(), "POST",
                                { inicio: inicio, fim: fim });
    estado.cortes.push(novo);
    estado.novoClipe = false;
    $("btn-novo-clipe").classList.remove("ativo");
    $("timeline-zoom").classList.remove("novo-clipe");
    selecionarCorte(novo);
    avisar("Corte manual criado (#" + novo.id + ").");
  } catch (erro) {
    avisar("Erro ao criar corte: " + erro.message);
    desenharZoom();
  }
}

function configurarLinhaAmpliada() {
  const canvas = $("timeline-zoom");
  const player = $("player");

  canvas.addEventListener("mousedown", (evento) => {
    if (!estado.video) return;
    if (!estado.janelaAmpliada) {
      avisar("Selecione um corte primeiro.");
      return;
    }
    evento.preventDefault();
    const t = tempoDoMouse(canvas, evento);
    const corte = estado.corteSelecionado;
    const dur = duracaoTotal();
    if (estado.novoClipe) {
      estado.arrasto = { modo: "novo", ancora: t, t: t };
      desenharZoom();
      return;
    }
    if (!corte || !estado.janelaAmpliada) {
      if (dur) player.currentTime = Math.min(Math.max(0, t), dur);
      return;
    }
    // Clicou perto de uma alça? No meio do clipe? Fora?
    const j = estado.janelaAmpliada;
    const xDe = (tempo) =>
      ((tempo - j.inicio) / (j.fim - j.inicio)) * canvas.clientWidth;
    const modo =
      Math.abs(xDe(t) - xDe(corte.inicio)) <= ZONA_ALCA ? "inicio"
      : Math.abs(xDe(t) - xDe(corte.fim)) <= ZONA_ALCA ? "fim"
      : (t >= corte.inicio && t <= corte.fim) ? "mover" : "vazio";
    if (modo === "vazio") {
      if (dur) player.currentTime = Math.min(Math.max(0, t), dur);
      return;
    }
    estado.arrasto = {
      modo: modo,
      ancora: t,
      t: t,
      inicio0: corte.inicio,
      fim0: corte.fim,
      alterou: false,
    };
  });

  window.addEventListener("mousemove", (evento) => {
    const arrasto = estado.arrasto;
    if (!arrasto || !estado.janelaAmpliada) return;
    const corte = estado.corteSelecionado;
    if (!corte && arrasto.modo !== "novo") return;
    const dur = duracaoTotal();
    arrasto.t = tempoDoMouse(canvas, evento);
    if (arrasto.modo === "novo") {
      desenharZoom();
      return;
    }
    const semEncaixe = evento.altKey;
    if (arrasto.modo === "mover") {
      // Move o clipe inteiro, mantendo a largura.
      const largura = arrasto.fim0 - arrasto.inicio0;
      let novoInicio = arrasto.inicio0 + (arrasto.t - arrasto.ancora);
      const teto = dur ? dur - largura : Infinity;
      novoInicio = Math.min(Math.max(0, novoInicio), Math.max(0, teto));
      corte.inicio = arredondar(novoInicio);
      corte.fim = arredondar(novoInicio + largura);
    } else if (arrasto.modo === "inicio") {
      // Estica/reduz pela borda esquerda (encaixa em fala, salvo Alt).
      let novoInicio = encaixar(arrasto.t, semEncaixe);
      novoInicio = Math.max(corte.fim - CLIPES_MAXIMO, novoInicio);
      novoInicio = Math.max(0, novoInicio);
      novoInicio = Math.min(corte.fim - CLIPES_MINIMO, novoInicio);
      corte.inicio = arredondar(novoInicio);
    } else { // "fim" — borda direita.
      let novoFim = encaixar(arrasto.t, semEncaixe);
      novoFim = Math.min(corte.inicio + CLIPES_MAXIMO, novoFim);
      if (dur) novoFim = Math.min(dur, novoFim);
      novoFim = Math.max(corte.inicio + CLIPES_MINIMO, novoFim);
      corte.fim = arredondar(novoFim);
    }
    if (corte.inicio !== arrasto.inicio0 || corte.fim !== arrasto.fim0) {
      arrasto.alterou = true;
      player.currentTime = corte.inicio; // o player acompanha o clipe.
      desenharLinhaDoTempo();
    }
    desenharZoom();
  });

  window.addEventListener("mouseup", async () => {
    const arrasto = estado.arrasto;
    if (!arrasto) return;
    estado.arrasto = null;
    if (arrasto.modo === "novo") {
      await criarCortePeloArrasto(arrasto);
      return;
    }
    const corte = estado.corteSelecionado;
    if (!corte || !arrasto.alterou) {
      desenharZoom();
      return;
    }
    // Só salva ao soltar o mouse (regra do Passo 71).
    const inicio = arredondar(corte.inicio);
    const fim = arredondar(corte.fim);
    const antes = { inicio: arrasto.inicio0, fim: arrasto.fim0 };
    try {
      await salvarTempos(corte, inicio, fim);
      empurrarDesfazer(corte, antes, { inicio: inicio, fim: fim });
      renderizarCortes();
    } catch (erro) {
      // O servidor recusou (ex.: menos de 3 s) — desfaz a mudança local.
      corte.inicio = antes.inicio;
      corte.fim = antes.fim;
      avisar("Erro ao salvar: " + erro.message);
      renderizarCortes();
    }
    desenharZoom();
  });

  // Roda do mouse: zoom centrado no cursor.
  canvas.addEventListener("wheel", (evento) => {
    const j = estado.janelaAmpliada;
    if (!j) return;
    evento.preventDefault();
    const dur = duracaoTotal();
    const t = tempoDoMouse(canvas, evento);
    const fator = evento.deltaY > 0 ? 1.25 : 0.8;
    let largura = (j.fim - j.inicio) * fator;
    if (dur) largura = Math.min(largura, dur);
    largura = Math.max(ZOOM_MINIMO, largura);
    const frac = (t - j.inicio) / (j.fim - j.inicio);
    let novoInicio = t - frac * largura;
    if (dur) novoInicio = Math.min(Math.max(0, novoInicio), dur - largura);
    novoInicio = Math.max(0, novoInicio);
    estado.janelaAmpliada = { inicio: novoInicio, fim: novoInicio + largura };
    desenharZoom();
    desenharLinhaDoTempo(); // o retângulo da linha do VOD acompanha.
  }, { passive: false });

  $("btn-novo-clipe").addEventListener("click", () => {
    estado.novoClipe = !estado.novoClipe;
    $("btn-novo-clipe").classList.toggle("ativo", estado.novoClipe);
    canvas.classList.toggle("novo-clipe", estado.novoClipe);
    if (estado.novoClipe) {
      avisar("Arraste na linha ampliada para criar o corte.");
    }
  });

  $("btn-ia").addEventListener("click", async () => {
    const corte = estado.corteSelecionado;
    if (!corte) { avisar("Selecione um corte primeiro."); return; }
    if (corte.inicio_ia == null || corte.fim_ia == null) {
      avisar("Este corte não tem tempos da IA.");
      return;
    }
    const antes = { inicio: corte.inicio, fim: corte.fim };
    try {
      await salvarTempos(corte,
                         arredondar(corte.inicio_ia),
                         arredondar(corte.fim_ia));
      empurrarDesfazer(corte, antes, { inicio: corte.inicio, fim: corte.fim });
      renderizarCortes();
      avisar("Tempos da IA restaurados.");
    } catch (erro) {
      avisar("Erro: " + erro.message);
    }
  });

  // Ctrl+Z desfaz a última mudança de tempo (fora de campos de texto).
  window.addEventListener("keydown", (evento) => {
    if (!(evento.ctrlKey || evento.metaKey) ||
        evento.key.toLowerCase() !== "z") return;
    const alvo = evento.target;
    const tag = ((alvo && alvo.tagName) || "").toLowerCase();
    if (tag === "input" || tag === "textarea" ||
        (alvo && alvo.isContentEditable)) return;
    evento.preventDefault();
    desfazerUltimo();
  });

  // A linha ampliada acompanha o player e a janela.
  player.addEventListener("timeupdate", desenharZoom);
  player.addEventListener("loadedmetadata", desenharZoom);
  player.addEventListener("durationchange", desenharZoom);
  window.addEventListener("resize", desenharZoom);
}

/* --- Passo 72: falas, decisão, textos e atalhos ------------------------ */

// Renderiza a lista de falas (transcrição). Texto da IA entra só por
// textContent; clicar leva o player até a fala; duplo clique corrige o
// texto (mesma regra de `salvar_texto`, no servidor).
function renderizarFalas() {
  const lista = $("lista-falas");
  lista.textContent = "";
  for (let i = 0; i < estado.falas.length; i++) {
    const seg = estado.falas[i];
    const item = el("li");
    if (estado.falaSelecionada === i) item.classList.add("selecionado");
    item.append(el("span", "hora", fmtTempo(seg.inicio)));
    item.append(el("span", null, seg.texto));
    item.addEventListener("click", () => {
      estado.falaSelecionada = i;
      $("player").currentTime = seg.inicio;
      renderizarFalas();
    });
    item.addEventListener("dblclick", () => editarFala(i, item));
    lista.append(item);
  }
  if (!estado.falas.length) {
    lista.append(el("li", null, "Sem transcrição — rode a transcrição primeiro."));
  }
}

// Duplo clique numa fala: campo de edição no lugar do texto; Enter ou sair
// do campo salva (PATCH /falas/{indice}); ESC cancela.
function editarFala(indice, item) {
  const seg = estado.falas[indice];
  item.textContent = "";
  item.append(el("span", "hora", fmtTempo(seg.inicio)));
  const campo = el("input");
  campo.type = "text";
  campo.value = seg.texto;
  let enviando = false;
  const salvar = async () => {
    if (enviando) return;
    enviando = true;
    const novo = campo.value.trim();
    if (novo && novo !== seg.texto.trim()) {
      try {
        const resposta = await apiEnvio(
          "/api/videos/" + encodeURIComponent(estado.video) +
          "/falas/" + indice, "PATCH", { texto: novo });
        estado.falas[indice] = resposta.segmento;
        avisar("Fala corrigida.");
      } catch (erro) {
        avisar("Erro ao corrigir a fala: " + erro.message);
      }
    }
    renderizarFalas();
  };
  campo.addEventListener("keydown", (evento) => {
    evento.stopPropagation();
    if (evento.key === "Enter") { evento.preventDefault(); salvar(); }
    if (evento.key === "Escape") { evento.preventDefault(); renderizarFalas(); }
  });
  campo.addEventListener("blur", salvar);
  item.append(campo);
  campo.focus();
  campo.select();
}

// Ajusta o clipe selecionado: com `usarFala`, a fala escolhida na lista
// vale; sem fala selecionada (ou sem `usarFala`), usa o tempo do player.
async function marcarBordaDaFala(borda, usarFala) {
  const corte = estado.corteSelecionado;
  if (!corte) { avisar("Selecione um corte primeiro."); return; }
  const seg = usarFala && estado.falaSelecionada != null
    ? estado.falas[estado.falaSelecionada] : null;
  let tempo = seg ? (borda === "inicio" ? seg.inicio : seg.fim)
                  : $("player").currentTime;
  tempo = arredondar(tempo);
  const inicio = borda === "inicio" ? tempo : corte.inicio;
  const fim = borda === "inicio" ? corte.fim : tempo;
  if (fim - inicio < CLIPES_MINIMO) {
    avisar("O clipe precisa de pelo menos " + CLIPES_MINIMO + " segundos.");
    return;
  }
  const antes = { inicio: corte.inicio, fim: corte.fim };
  try {
    await salvarTempos(corte, inicio, fim);
    empurrarDesfazer(corte, antes, { inicio: corte.inicio, fim: corte.fim });
    renderizarCortes();
    avisar(borda === "inicio" ? "Início marcado." : "Fim marcado.");
  } catch (erro) {
    avisar("Erro: " + erro.message);
  }
}

// Passo 72: os painéis acompanham o corte selecionado (campos preenchidos
// e botões habilitados só com corte).
function atualizarPaineis() {
  const corte = estado.corteSelecionado;
  const sem = !corte;
  // Passo 73: enquanto o pipeline roda, nada escreve (o servidor devolve
  // 409; desabilitar aqui só evita o pedido inútil). Passo 74: o mesmo
  // enquanto a exportação roda (ela grava `arquivo` em cortes.json).
  for (const id of ["btn-aprovar", "btn-descartar", "sel-motivo", "sel-tipo",
                    "campo-titulo", "campo-descricao", "campo-tags",
                    "btn-copiar", "btn-gerar-textos",
                    "btn-comecar-aqui", "btn-terminar-aqui"]) {
    $(id).disabled = sem || estado.processando || estado.exportando;
  }
  // "Novo clipe" existe mesmo sem corte selecionado; só trava rodando algo.
  $("btn-novo-clipe").disabled = estado.processando || estado.exportando;
  atualizarBotaoExportar();
  $("motivo-outro").hidden = true;
  if (sem) {
    $("campo-titulo").value = "";
    $("campo-descricao").value = "";
    $("campo-tags").value = "";
    return;
  }
  $("campo-titulo").value = corte.titulo || "";
  $("campo-descricao").value = corte.descricao || "";
  $("campo-tags").value = (corte.tags || []).join(", ");
  $("sel-tipo").value = corte.categoria || "";
  const status = corte.status || "pendente";
  const motivo = corte.motivo_descarte || "";
  $("sel-motivo").value = motivo || estado.motivos[0] || "";
  if (motivo === "outro") {
    $("motivo-outro").hidden = false;
    $("motivo-outro").value = corte.motivo_texto || "";
  }
  $("btn-aprovar").disabled = status === "aprovado" || estado.processando ||
    estado.exportando;
  $("btn-descartar").disabled = status === "descartado" ||
    estado.processando || estado.exportando;
}

// Envia um PATCH de decisão/tipo e mantém o objeto local em dia.
async function patchCorte(corpo) {
  const corte = estado.corteSelecionado;
  if (!corte) { avisar("Selecione um corte primeiro."); return; }
  try {
    const atualizado = await apiEnvio(caminhoCortes() + "/" + corte.id,
                                      "PATCH", corpo);
    Object.assign(corte, atualizado);
    renderizarCortes();
    return corte;
  } catch (erro) {
    avisar("Erro: " + erro.message);
    return null;
  }
}

// Passo 72 item 1: aprovar, descartar (motivo obrigatório; "outro" abre a
// caixa de texto) e avançar para o próximo pendente.
async function aprovarCorte() {
  if (await patchCorte({ status: "aprovado" })) avisar("Corte aprovado.");
}

async function descartarCorte() {
  const motivo = $("sel-motivo").value;
  if (!motivo) { avisar("Escolha o motivo do descarte."); return; }
  const corpo = { status: "descartado", motivo_descarte: motivo };
  if (motivo === "outro") {
    const texto = $("motivo-outro").value.trim();
    if (!texto) {
      avisar("Descreva o motivo (campo \"outro\").");
      $("motivo-outro").focus();
      return;
    }
    corpo.motivo_texto = texto;
  }
  if (await patchCorte(corpo)) avisar("Corte descartado.");
}

function proximoPendente() {
  const pendentes = estado.cortes
    .filter((c) => (c.status || "pendente") === "pendente")
    .sort((a, b) => a.inicio - b.inicio);
  if (!pendentes.length) { avisar("Não há mais cortes pendentes."); return; }
  const atual = estado.corteSelecionado;
  let escolha = pendentes[0];
  if (atual) {
    const depois = pendentes.find((c) => c.inicio > atual.inicio);
    if (depois) escolha = depois;
  }
  selecionarCorte(escolha);
}

// Passo 72 item 4: título, descrição e tags salvam ao sair do campo.
async function salvarTextosDoCampo() {
  const corte = estado.corteSelecionado;
  if (!corte) return;
  const titulo = $("campo-titulo").value.trim();
  const descricao = $("campo-descricao").value.trim();
  const tags = $("campo-tags").value.trim();
  const corpo = {};
  if (titulo !== (corte.titulo || "")) corpo.titulo = titulo;
  if (descricao !== (corte.descricao || "")) corpo.descricao = descricao;
  if (tags !== (corte.tags || []).join(", ")) corpo.tags = tags;
  if (!Object.keys(corpo).length) return;
  const atualizado = await patchCorte(corpo);
  if (atualizado) avisar("Textos salvos.");
}

async function copiarTextos() {
  const corte = estado.corteSelecionado;
  if (!corte) return;
  const texto = [corte.titulo || "", corte.descricao || "",
                 (corte.tags || []).join(", ")].filter(Boolean).join("\n");
  try {
    await navigator.clipboard.writeText(texto);
    avisar("Textos copiados.");
  } catch (erro) {
    avisar("Não foi possível copiar: " + erro.message);
  }
}

// Passo 72 item 4: a IA preenche título, descrição e tags do corte.
async function gerarTextosDaIA() {
  const corte = estado.corteSelecionado;
  if (!corte) { avisar("Selecione um corte primeiro."); return; }
  avisar("Gerando textos…");
  try {
    const atualizado = await apiEnvio(
      "/api/videos/" + encodeURIComponent(estado.video) +
      "/gerar-textos?corte_id=" + corte.id, "POST", {});
    Object.assign(corte, atualizado);
    atualizarPaineis();
    renderizarCortes();
    avisar("Textos gerados.");
  } catch (erro) {
    avisar(erro.message);
  }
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

/* --- Passo 72: ligação dos painéis e atalhos --------------------------- */

// Motivos de descarte vêm do servidor (fonte única com `revisar.py`).
async function carregarMotivos() {
  try {
    estado.motivos = await api("/api/motivos");
  } catch (erro) {
    estado.motivos = [];
  }
  const sel = $("sel-motivo");
  sel.textContent = "";
  for (const motivo of estado.motivos) {
    const opcao = el("option");
    opcao.value = motivo;
    opcao.textContent = motivo;
    sel.append(opcao);
  }
}

function configurarPaineis() {
  $("btn-aprovar").addEventListener("click", aprovarCorte);
  $("btn-descartar").addEventListener("click", descartarCorte);
  $("btn-proximo").addEventListener("click", proximoPendente);
  $("sel-motivo").addEventListener("change", (evento) => {
    const outro = evento.target.value === "outro";
    $("motivo-outro").hidden = !outro;
    if (outro) $("motivo-outro").focus();
  });
  $("sel-tipo").addEventListener("change", (evento) => {
    if (evento.target.value) patchCorte({ categoria: evento.target.value });
  });
  for (const id of ["campo-titulo", "campo-descricao", "campo-tags"]) {
    $(id).addEventListener("blur", salvarTextosDoCampo);
  }
  $("btn-copiar").addEventListener("click", copiarTextos);
  $("btn-gerar-textos").addEventListener("click", gerarTextosDaIA);
  $("btn-comecar-aqui").addEventListener("click",
    () => marcarBordaDaFala("inicio", true));
  $("btn-terminar-aqui").addEventListener("click",
    () => marcarBordaDaFala("fim", true));
  // Passo 73: botão "Processar" da coluna de vídeos.
  $("btn-processar").addEventListener("click", processarVideo);
  // Passo 74: botões de exportação.
  $("btn-exportar").addEventListener("click", exportarVideo);
  $("btn-abrir-pasta").addEventListener("click", abrirPasta);
  // Passo 75: botão "Encerrar" do topo.
  $("btn-encerrar").addEventListener("click", encerrarServidor);
}

// Passo 72 item 5: atalhos globais — Espaço toca, A aprova, D descarta,
// I marca início, O marca fim, setas cima/baixo trocam de clipe, setas
// lado andam 1 s. Todos ignorados enquanto se digita em um campo.
function configurarAtalhos() {
  window.addEventListener("keydown", (evento) => {
    if (evento.ctrlKey || evento.metaKey || evento.altKey) return;
    const alvo = evento.target;
    const tag = ((alvo && alvo.tagName) || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select" ||
        (alvo && alvo.isContentEditable)) return;
    const player = $("player");
    switch (evento.key) {
      case " ":
        evento.preventDefault();
        if (player.paused) player.play(); else player.pause();
        break;
      case "a": case "A":
        evento.preventDefault();
        aprovarCorte();
        break;
      case "d": case "D":
        evento.preventDefault();
        descartarCorte();
        break;
      case "i": case "I":
        evento.preventDefault();
        marcarBordaDaFala("inicio", false);
        break;
      case "o": case "O":
        evento.preventDefault();
        marcarBordaDaFala("fim", false);
        break;
      case "ArrowUp":
        evento.preventDefault();
        trocarClipeSeta(-1);
        break;
      case "ArrowDown":
        evento.preventDefault();
        trocarClipeSeta(1);
        break;
      case "ArrowLeft":
        evento.preventDefault();
        player.currentTime = Math.max(0, player.currentTime - 1);
        break;
      case "ArrowRight":
        evento.preventDefault();
        player.currentTime = Math.min(duracaoTotal() || player.currentTime + 1,
                                      player.currentTime + 1);
        break;
      default:
        break;
    }
  });
}

// Setas cima/baixo: vai ao clipe pendente/aprovado anterior ou seguinte
// (na ordem do tempo) a partir do selecionado.
function trocarClipeSeta(direcao) {
  const lista = cortesVisiveis();
  if (!lista.length) return;
  const atual = estado.corteSelecionado;
  const indice = atual ? lista.findIndex((c) => c.id === atual.id) : -1;
  const novo = indice + direcao;
  if (novo < 0 || novo >= lista.length) {
    avisar(direcao < 0 ? "Primeiro clipe da lista." : "Último clipe da lista.");
    return;
  }
  selecionarCorte(lista[novo]);
}

/* --- início ------------------------------------------------------------ */

configurarPlayer();
configurarFiltros();
configurarLinhaDoTempo();
configurarLinhaAmpliada();
configurarPaineis();
configurarAtalhos();
iniciarPrevia();
carregarMotivos();
carregarVideos();
// Passo 73: sem vídeo selecionado, esconde o painel e desliga o botão.
atualizarProcessamento();