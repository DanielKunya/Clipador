/* Passo 78: tela do editor — esqueleto.
   Os detalhes (layout, atalhos, linha do tempo) vêm nos Passos 79, 81 e 82.
   Texto só via textContent ou value. */
"use strict";

/* Passo 79 decide quando ir para esta tela (vídeo com cortes registrados);
   Passo 81 preenche título, descrição, tags, falas e marcações. */
function abrirTelaEditor(dadosVideo) {
  const titulo = document.getElementById("titulo-video");
  if (titulo) {
    setTexto(titulo, (dadosVideo && dadosVideo.nome) || "");
  }
  mostrarTela("tela-editor");
}