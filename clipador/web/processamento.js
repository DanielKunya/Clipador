/* Passo 78: tela de processamento — esqueleto.
   Os detalhes (etapas, log, "bloco N de M") vêm nos Passos 79 e 80.
   Texto só via textContent ou value. */
"use strict";

/* Passo 79 liga este campo ao seletor nativo do Windows; por enquanto só
   mostra o que vier. */
function preencherCampoArquivo(caminho) {
  const campo = document.getElementById("campo-arquivo");
  if (campo) {
    campo.value = caminho || "";
  }
}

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