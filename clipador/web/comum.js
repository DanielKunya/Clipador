/* Passo 78: utilidades comuns das duas telas.
   Regra do projeto: texto da IA ou do usuário só entra na página via
   textContent ou value — nunca innerHTML. */
"use strict";

/* Troca a tela visível: uma aparece, a outra some. */
function mostrarTela(idTela) {
  for (const tela of document.querySelectorAll(".tela")) {
    if (tela.id === idTela) {
      tela.hidden = false;
    } else {
      tela.hidden = true;
    }
  }
}

/* Escreve texto puro em um elemento (segurança: nunca HTML). */
function setTexto(el, texto) {
  el.textContent = texto;
}

/* Chamado pelo botão "Fechar" das duas telas: encerra o servidor e o
   pipeline (rota /api/encerrar do Passo 75). */
function pedirParaEncerrar() {
  fetch("/api/encerrar", { method: "POST" })
    .catch(function () { /* o servidor pode já ter ido; tudo bem */ });
}

document.addEventListener("DOMContentLoaded", function () {
  const btnProcessamento = document.getElementById("btn-fechar-processamento");
  const btnEditor = document.getElementById("btn-fechar-editor");
  if (btnProcessamento) {
    btnProcessamento.addEventListener("click", function () {
      // Passo 80: Fechar durante o processamento pede confirmação (a
      // bandeira vem da sondagem em processamento.js).
      if (window.processamentoAtivo &&
          !window.confirm("O processamento ainda está rodando. " +
                          "Fechar mesmo assim?")) {
        return;
      }
      pedirParaEncerrar();
    });
  }
  if (btnEditor) {
    btnEditor.addEventListener("click", pedirParaEncerrar);
  }
});