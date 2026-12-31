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

/* Passo 85: chamado só pelo botão "Fechar" da tela de processamento —
   encerra o programa de vez: o servidor, o `main.py` do pipeline e os
   ffmpeg (rota /api/encerrar do Passo 75; o `taskkill /T /F` leva a árvore
   inteira junto, incluindo ffmpeg órfão de exportação ou proxy). */
function pedirParaEncerrar() {
  fetch("/api/encerrar", { method: "POST" })
    .catch(function () { /* o servidor pode já ter ido; tudo bem */ });
}

/* Passo 85: "Fechar" no editor NÃO encerra nada — volta para a tela de
   processamento (o servidor continua no ar). `processamento.js`
   re-renderiza o estado atual via `aoVoltarProcessamento()`. */
function fecharEditor() {
  mostrarTela("tela-processamento");
  if (typeof aoVoltarProcessamento === "function") {
    aoVoltarProcessamento();
  }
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
    // Passo 85: no editor, "Fechar" volta para a tela de processamento.
    btnEditor.addEventListener("click", fecharEditor);
  }
});