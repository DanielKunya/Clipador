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

/* ---------- carregamento ---------- */

/* Passo 81: carrega cortes e transcrição do vídeo e monta a tela. */
function carregarEditor(dadosVideo) {
  editorVideo = dadosVideo;
  const titulo = document.getElementById("titulo-video");
  if (titulo) {
    setTexto(titulo, (dadosVideo && dadosVideo.nome) || "");
  }
  const video = document.getElementById("video-editor");
  if (video) {
    video.src = baseApiEditor() + "/midia";
  }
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
    video.addEventListener("timeupdate", atualizarFalas);
  }
  document.addEventListener("keydown", aoDigitarAtalho);
});