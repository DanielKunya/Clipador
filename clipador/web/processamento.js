/* Passo 78/79/80: tela de processamento.
   Passo 79: clicar no campo "Arquivo" abre o seletor nativo do Windows
   (js_api do pywebview); sem pywebview, mostra a lista dos arquivos de
   videos/. Ao escolher: com cortes, vai para o editor; sem cortes, começa
   a processar (o pipeline continua de onde parou).
   Passo 80: a lista de etapas mostra os nomes e os estados
   (✓ pronta, ◌ girando, ○ esperando, ✕ falhou), a etapa "Encontrar
   momentos" mostra "bloco N de M", o Log mostra as últimas 300 linhas e
   rola sozinho; se falhar, mensagem vermelha com "Tentar de novo" e
   "Copiar erro"; ao terminar, vai sozinho para o editor (ou avisa
   "Nenhum trecho passou da nota mínima" se não sobrou corte).
   Texto só via textContent ou value. */
"use strict";

/* Passo 80: nomes das etapas da tela, na ordem de `main.ETAPAS`. */
const NOMES_ETAPAS = {
  audio: "Extrair áudio",
  transcrever: "Transcrever",
  eventos: "Detectar risadas",
  notas: "Encontrar momentos",
  reavaliar: "Rever os melhores",
  selecionar: "Selecionar",
  cortar: "Cortar",
  textos: "Títulos e tags",
  miniatura: "Miniaturas",
};

/* Passo 80: marcadores de cada estado da etapa. */
const MARCADORES_ETAPA = {
  pronta: "✓",
  rodando: "◌",
  esperando: "○",
  falhou: "✕",
};

/* Passo 80: o vídeo em acompanhamento ({id, nome} ou null). */
let videoAcompanhado = null;
/* Passo 80: id do setInterval da sondagem (ou null quando parada). */
let intervaloSondagem = null;
/* Passo 80: último texto de erro (para o botão "Copiar erro"). */
let ultimoErro = "";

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

/* ---------- Passo 80: etapas, log e aviso ---------- */

/* Passo 80: situação de uma etapa — "pronta" (✓), "rodando" (◌),
   "esperando" (○) ou "falhou" (✕). Todas as anteriores à etapa atual já
   concluíram (é o que `progresso.json` garante); a atual roda (ou falhou,
   quando o processo terminou com código diferente de zero); as depois
   esperam. */
function situacaoDaEtapa(indice, estado) {
  const ordem = estado.ordem || Object.keys(NOMES_ETAPAS);
  const atual = ordem.indexOf(estado.etapa);
  if (estado.processando) {
    if (atual < 0 || indice < atual) {
      return "pronta";
    }
    if (indice === atual) {
      return "rodando";
    }
    return "esperando";
  }
  if (estado.etapa === "concluido") {
    return "pronta"; // pipeline inteiro passou (código 0 ou falha no fim)
  }
  if (estado.codigo !== null && estado.codigo !== 0) {
    if (indice < atual) {
      return "pronta";
    }
    if (indice === atual) {
      return "falhou";
    }
    return "esperando";
  }
  return "esperando"; // nunca rodou
}

/* Passo 80: redesenha a lista de etapas (uma entrada por etapa, com o
   marcador do estado; a etapa "notas" mostra "bloco N de M"). */
function renderizarEtapas(estado) {
  const lista = document.getElementById("lista-etapas");
  if (!lista) {
    return;
  }
  const ordem = estado.ordem || Object.keys(NOMES_ETAPAS);
  lista.replaceChildren(); // limpa sem innerHTML
  ordem.forEach(function (chave, indice) {
    const situacao = situacaoDaEtapa(indice, estado);
    const item = document.createElement("li");
    item.className = "etapa-" + situacao;
    const nome = document.createElement("span");
    let texto = "Etapa " + (indice + 1) + " - " + (NOMES_ETAPAS[chave] || chave);
    if (chave === "notas" && estado.blocos) {
      // Passo 80: "bloco 12 de 100" — enquanto roda, o bloco atual já
      // começou, então conta o próximo; concluída, mostra o total.
      let numero = estado.blocos.feitos;
      if (situacao === "rodando") {
        numero = Math.min(numero + 1, estado.blocos.total);
      }
      texto += " (bloco " + numero + " de " + estado.blocos.total + ")";
    }
    setTexto(nome, texto);
    const marcador = document.createElement("span");
    marcador.className = "etapa-marcador" +
      (situacao === "rodando" ? " girando" : "");
    setTexto(marcador, MARCADORES_ETAPA[situacao]);
    item.appendChild(nome);
    item.appendChild(marcador);
    lista.appendChild(item);
  });
}

/* Passo 80: mostra as últimas linhas do log (o servidor já manda no máximo
   300) e rola sozinho até o fim. */
function mostrarLog(linhas) {
  const log = document.getElementById("log-processamento");
  if (!log) {
    return;
  }
  setTexto(log, (linhas || []).join("\n"));
  log.scrollTop = log.scrollHeight;
}

/* Passo 80: mensagem vermelha; com `comBotoes` mostra "Tentar de novo" e
   "Copiar erro" (falha de processamento). */
function mostrarAviso(texto, comBotoes) {
  const aviso = document.getElementById("aviso-processamento");
  const btnTentar = document.getElementById("btn-tentar-de-novo");
  const btnCopiar = document.getElementById("btn-copiar-erro");
  if (!aviso) {
    return;
  }
  setTexto(document.getElementById("aviso-texto"), texto);
  aviso.hidden = false;
  if (btnTentar) {
    btnTentar.hidden = !comBotoes;
  }
  if (btnCopiar) {
    btnCopiar.hidden = !comBotoes;
  }
}

/* Passo 80: esconde a mensagem (volta a processar ou deu certo). */
function esconderAviso() {
  const aviso = document.getElementById("aviso-processamento");
  if (aviso) {
    aviso.hidden = true;
  }
}

/* ---------- Passo 80: sondagem do estado ---------- */

/* Passo 80: pergunta ao servidor o estado do processamento e atualiza a
   tela. Quando termina: código 0 → editor (ou aviso de zero cortes);
   código != 0 → mensagem vermelha com os botões. */
function sondarProcessamento() {
  if (!videoAcompanhado) {
    return;
  }
  const url = "/api/videos/" +
              encodeURIComponent(videoAcompanhado.id) + "/processamento";
  fetch(url)
    .then(function (resposta) { return resposta.json(); })
    .then(function (estado) {
      // Passo 80 item 7: o botão Fechar usa esta bandeira para pedir
      // confirmação enquanto o processamento roda.
      window.processamentoAtivo = estado.processando;
      renderizarEtapas(estado);
      mostrarLog(estado.linhas);
      if (estado.processando) {
        esconderAviso();
        return;
      }
      pararSondagem();
      if (estado.codigo !== null && estado.codigo !== 0) {
        ultimoErro = estado.aviso ||
                     "O processamento terminou com erro.";
        mostrarAviso(ultimoErro, true);
        return;
      }
      if (estado.etapa === "concluido") {
        terminarComSucesso();
      }
    })
    .catch(function () { /* servidor fora do ar; tenta de novo no próximo */ });
}

/* Passo 80: pipeline terminou com sucesso — com cortes, vai sozinho para o
   editor; sem cortes, avisa "Nenhum trecho passou da nota mínima". */
function terminarComSucesso() {
  const url = "/api/videos/" +
              encodeURIComponent(videoAcompanhado.id) + "/cortes";
  fetch(url)
    .then(function (resposta) { return resposta.json(); })
    .then(function (cortes) {
      if (cortes && cortes.length > 0) {
        abrirTelaEditor({ id: videoAcompanhado.id,
                          nome: videoAcompanhado.nome });
        return;
      }
      window.processamentoAtivo = false;
      mostrarAviso("Nenhum trecho passou da nota mínima.", false);
    })
    .catch(function () {
      mostrarAviso("Não consegui ler os cortes gerados.", false);
    });
}

/* Passo 80: liga/desliga a sondagem de 1 segundo. */
function comecarSondagem() {
  pararSondagem();
  intervaloSondagem = setInterval(sondarProcessamento, 1000);
  sondarProcessamento();
}

function pararSondagem() {
  if (intervaloSondagem !== null) {
    clearInterval(intervaloSondagem);
    intervaloSondagem = null;
  }
}

/* Passo 85: chamado pelo "Fechar" do editor (`fecharEditor`, em comum.js)
   quando a tela volta para cá. Mostra o estado atual (etapas + log) SEM
   abrir o editor de novo — se o processamento já terminou, a tela fica
   como está; se ainda roda, retoma a sondagem de 1 segundo. */
function aoVoltarProcessamento() {
  if (!videoAcompanhado) {
    return; // nada acompanhando (ex.: chegou pela lista de vídeos)
  }
  const url = "/api/videos/" +
              encodeURIComponent(videoAcompanhado.id) + "/processamento";
  fetch(url)
    .then(function (resposta) { return resposta.json(); })
    .then(function (estado) {
      window.processamentoAtivo = estado.processando;
      renderizarEtapas(estado);
      mostrarLog(estado.linhas);
      if (estado.processando) {
        esconderAviso();
        if (intervaloSondagem === null) {
          comecarSondagem();
        }
        return;
      }
      pararSondagem();
      if (estado.codigo !== null && estado.codigo !== 0) {
        ultimoErro = estado.aviso ||
                     "O processamento terminou com erro.";
        mostrarAviso(ultimoErro, true);
        return;
      }
      if (estado.etapa === "concluido") {
        // Já existem cortes (foi por isso que o editor abriu antes);
        // aqui a tela só fica marcada como concluída, sem voltar ao editor.
        esconderAviso();
      }
    })
    .catch(function () { /* servidor fora do ar; nada a atualizar */ });
}

/* Passo 80: "Tentar de novo" — roda o pipeline outra vez (main.py continua
   de onde parou, pelo progresso.json) e volta a sondar. */
function tentarDeNovo() {
  if (!videoAcompanhado) {
    return;
  }
  esconderAviso();
  fetch("/api/videos/" + encodeURIComponent(videoAcompanhado.id) +
        "/processar", { method: "POST" })
    .catch(function () { /* o 409 (já roda) não muda nada */ });
  comecarSondagem();
}

/* Passo 80: "Copiar erro" — leva o aviso (ou o log) para a área de
   transferência. */
function copiarErro() {
  const texto = ultimoErro;
  if (!texto) {
    return;
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(texto).catch(function () { /* ignora */ });
    return;
  }
  // Navegadores/contexts sem clipboard: truque da textarea temporária.
  const apoio = document.createElement("textarea");
  apoio.value = texto;
  document.body.appendChild(apoio);
  apoio.select();
  try {
    document.execCommand("copy");
  } catch (erro) { /* ignora */ }
  document.body.removeChild(apoio);
}

/* ---------- Passo 79: escolher o arquivo ---------- */

/* Passo 79: decide o destino depois de escolher um vídeo — com cortes,
   abre o editor; sem cortes, dispara o processamento (POST /processar,
   que roda `main.py <video>` e continua de onde parou) e passa a
   acompanhar a tela de processamento (Passo 80). */
function seguirVideoEscolhido(id, nome, temCortes) {
  if (temCortes) {
    abrirTelaEditor({ id: id, nome: nome });
    return;
  }
  videoAcompanhado = { id: id, nome: nome };
  fetch("/api/videos/" + encodeURIComponent(id) + "/processar",
        { method: "POST" })
    .catch(function () { /* o 409 (já está rodando) não é problema */ });
  comecarSondagem();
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

/* Passo 79/80: liga o campo "Arquivo" ao modo certo assim que a página
   abre; os botões de falha também ficam prontos aqui. */
document.addEventListener("DOMContentLoaded", function () {
  const campo = document.getElementById("campo-arquivo");
  const btnTentar = document.getElementById("btn-tentar-de-novo");
  const btnCopiar = document.getElementById("btn-copiar-erro");
  if (btnTentar) {
    btnTentar.addEventListener("click", tentarDeNovo);
  }
  if (btnCopiar) {
    btnCopiar.addEventListener("click", copiarErro);
  }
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