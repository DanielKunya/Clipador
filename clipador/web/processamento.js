/* Passo 78/79: tela de processamento.
   Passo 79: clicar no campo "Arquivo" abre o seletor nativo do Windows
   (js_api do pywebview); sem pywebview, mostra a lista dos arquivos de
   videos/. Ao escolher: com cortes, vai para o editor; sem cortes, começa
   a processar (o pipeline continua de onde parou).
   Os detalhes (etapas, log, "bloco N de M") vêm no Passo 80.
   Texto só via textContent ou value. */
"use strict";

/* Passo 79: a API nativa do pywebview (ou null no navegador comum). */
function apiNativa() {
  return (window.pywebview && window.pywebview.api) || null;
}

/* Passo 79: espera o pywebview se apresentar; sem ele (navegador), chama
   mesmo assim depois de um prazo curto — quem decide é `apiNativa()`. */
function quandoPywebviewPronto(callback) {
  if (apiNativa()) {
    callback();
    return;
  }
  let chamado = false;
  const disparar = function () {
    if (chamado) {
      return;
    }
    chamado = true;
    window.removeEventListener("pywebviewready", disparar);
    callback();
  };
  window.addEventListener("pywebviewready", disparar);
  setTimeout(disparar, 600);
}

/* Passo 79: mostra o caminho escolhido no campo (só leitura, é informativo). */
function preencherCampoArquivo(caminho) {
  const campo = document.getElementById("campo-arquivo");
  if (campo) {
    campo.value = caminho || "";
  }
}

/* Passo 79: decide o destino depois de escolher um vídeo — com cortes,
   abre o editor; sem cortes, dispara o processamento (POST /processar,
   que roda `main.py <video>` e continua de onde parou). */
function seguirVideoEscolhido(id, nome, temCortes) {
  if (temCortes) {
    abrirTelaEditor({ id: id, nome: nome });
    return;
  }
  fetch("/api/videos/" + encodeURIComponent(id) + "/processar",
        { method: "POST" })
    .catch(function () { /* o aviso chega pelo log (Passo 80) */ });
}

/* Passo 79: clique no campo "Arquivo" — seletor nativo do Windows via
   js_api; o registro do caminho é feito no servidor (dados/videos.json),
   o vídeo nunca é copiado. */
function escolherPeloSeletorNativo() {
  const api = apiNativa();
  if (!api) {
    return;
  }
  api.escolher_arquivo()
    .then(function (resultado) {
      if (!resultado || !resultado.escolheu) {
        return; // usuário cancelou
      }
      preencherCampoArquivo(resultado.nome);
      seguirVideoEscolhido(resultado.id, resultado.nome, resultado.tem_cortes);
    })
    .catch(function () { /* pywebview pode reclamar se a janela fechou */ });
}

/* Passo 79: modo navegador — sem pywebview, o campo vira uma lista dos
   arquivos de videos/ (GET /api/videos já existe). */
function montarListaDeVideos() {
  const campo = document.getElementById("campo-arquivo");
  const lista = document.getElementById("lista-videos");
  if (!campo || !lista) {
    return;
  }
  campo.hidden = true;
  fetch("/api/videos")
    .then(function (resposta) { return resposta.json(); })
    .then(function (videos) {
      lista.replaceChildren(); // limpa sem innerHTML
      for (const video of videos) {
        const opcao = document.createElement("option");
        opcao.value = video.nome;
        opcao.dataset.cortes = String(video.cortes || 0);
        setTexto(opcao, video.nome);
        lista.appendChild(opcao);
      }
      lista.hidden = false;
    })
    .catch(function () { /* sem servidor, nada a listar */ });
  lista.addEventListener("change", function () {
    const opcao = lista.selectedOptions[0];
    if (!opcao || !opcao.value) {
      return;
    }
    const cortes = Number(opcao.dataset.cortes || 0);
    preencherCampoArquivo(opcao.value);
    seguirVideoEscolhido(opcao.value, opcao.value, cortes > 0);
  });
}

/* Passo 79: liga o campo "Arquivo" ao modo certo assim que a página abre. */
document.addEventListener("DOMContentLoaded", function () {
  const campo = document.getElementById("campo-arquivo");
  quandoPywebviewPronto(function () {
    if (apiNativa()) {
      if (campo) {
        campo.addEventListener("click", escolherPeloSeletorNativo);
      }
    } else {
      montarListaDeVideos();
    }
  });
});

/* Passo 80 vai montar a lista de etapas com os estados ✓ / ◌ / ○ / ✕. */
function adicionarLinhaLog(texto) {
  const log = document.getElementById("log-processamento");
  if (!log) {
    return;
  }
  const linha = document.createElement("div");
  setTexto(linha, texto);
  log.appendChild(linha);
  log.scrollTop = log.scrollHeight;
}