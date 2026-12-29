# Clipador: tarefas (correções e interface nova)

Substitui o arquivo de correções anterior (57 a 63).

## Regras
1. Um passo por vez, na ordem. Não comece o próximo sem o anterior funcionando.
2. Leia o arquivo inteiro antes de editar. Mude só o que o passo pede.
3. Ao terminar: `python -m pytest` tem que passar. Depois `git add -A` e `git commit -m "PassoNN"`.
4. Onde houver "Teste manual", peça ao usuário para testar e ESPERE a resposta.
5. Se o código não bater com o que está escrito, PARE e pergunte.
6. Os passos 58 e 63 não existem mais: a interface nova resolve os dois.

---
# PARTE A: correções

## PASSO 57: teste da placa de vídeo
**Alterar:** `clipador/util.py`.
**Por quê:** o NVENC recusa quadros muito pequenos; com 64x64 o teste falha em placa boa e tudo vai para o processador.
1. Em `tem_nvenc`, troque `s=64x64` por `s=256x256`.
**Teste manual:** `python diagnostico.py` mostra OK no `h264_nvenc`.

## PASSO 59: a IA também procura o interessante
**Alterar:** `clipador/notas.py`.
Troque o PROMPT inteiro por:
```
Você seleciona os melhores momentos de uma live para virar vídeo curto. Cada linha começa com o seu número: L1, L2, L3, ...
Existem dois tipos de momento, e os dois valem igual:
- engracado: reações exageradas, erros e sustos, zoeira entre pessoas, respostas absurdas, *RISADA* e *GRITO*.
- interessante: dica útil, história com começo e fim, opinião forte que gera conversa, revelação, emoção, discussão.
Cada trecho deve incluir a preparação e o desfecho e durar entre 10 e 60 segundos.
Responda com linha_inicio e linha_fim (os números das linhas L<n>), categoria, nota e motivo.
Use somente linhas que existem no bloco.
Nota, dentro do tipo do trecho: 0-3 não prende, 4-5 fraco, 6-7 bom, 8-10 excelente.
Se não houver momento de nenhum dos dois tipos, devolva a lista vazia. O motivo deve ter no máximo 15 palavras.
```

## PASSO 60: o .txt certo para cada clipe
**Alterar:** `clipador/textos.py`, testes.
**Por quê:** ao refazer, os `id` mudam e um `corte_XXX.txt` pode ficar com a descrição de outro clipe.
1. Em `textos.executar`, apague `clipes/corte_*.txt` no começo e, no fim, chame `salvar_txt` para todo corte não descartado que tenha título (inclusive os editados).
2. Corrija "cipes" para "clipes" em mensagens e variáveis.

## PASSO 61: teste que falha fora do Windows
**Alterar:** `tests/test_app.py`.
1. Em `test_encerrar_mata_processos_filhos_e_age_com_atraso`, simule também `app.os.kill` e verifique o caminho do sistema atual (`taskkill` no Windows, `os.kill` nos outros).

## PASSO 62: quantidade de clipes proporcional à duração
**Alterar:** `config.py`, `clipador/reavaliar.py`, `clipador/selecionar.py`, testes.
**Por quê:** o limite é 15 para qualquer duração; live de 2 h e de 6 h saem iguais.
1. Em `config.py`: `CORTES_POR_HORA = 10`, `MAX_CORTES_MINIMO = 15`. Apague `MAX_CORTES` e `TOP_REAVALIAR`.
2. Em `selecionar.py`, crie `limite_de_cortes(duracao) = max(MAX_CORTES_MINIMO, int(duracao / 3600 * CORTES_POR_HORA))`.
3. `selecionar` usa esse limite. `reavaliar` avalia `2 * limite_de_cortes(duracao)` candidatos.
4. O limite é um teto: `NOTA_MINIMA` continua valendo. Imprima "candidatos: N, acima da nota: M, limite: L".
**Teste:** 30 min dá 15; 2 h dá 20; 6 h dá 60.

## PASSO 64: áudio dessincronizado
**Alterar:** `clipador/audio.py`, `clipador/cortar.py`, testes. **Criar:** `diagnostico_video.py`.
**Por quê:** VODs de live podem ter buracos no áudio (queda de conexão). Hoje o corte e o `audio.wav` "encolhem" o buraco, e dali em diante o som e as legendas ficam adiantados.
1. `diagnostico_video.py <video>`: mostre, via ffprobe, codec, `start_time`, duração, `r_frame_rate` e `avg_frame_rate` de cada faixa.
2. Em `audio.py`, adicione `aresample=async=1:first_pts=0` ao filtro de áudio (nos dois casos: uma faixa e várias).
3. Em `cortar.py`, coloque `aresample=async=1:first_pts=0` ANTES do `loudnorm` (nos dois casos) e adicione `-fps_mode cfr` à saída.
**Teste manual:** rodar `diagnostico_video.py` no VOD com problema e mostrar o resultado. Depois `--refazer audio` e conferir o mesmo clipe, no começo e no fim do VOD.
Se continuar dessincronizado, PARE e peça: o resultado do diagnóstico, qual arquivo falha (clipe horizontal, vertical ou compilado) e se o VOD original está em sincronia naquele minuto.

## PASSO 65: pasta samples (exemplos do que é bom)
**Criar:** `clipador/samples.py`, `samples/engracado/`, `samples/interessante/`, testes. **Alterar:** `main.py`, `notas.py`, `reavaliar.py`, `.gitignore`.
**Por quê:** o usuário quer ensinar o gosto com clipes prontos, sem avaliar centenas de cortes.
1. Para cada vídeo novo nas duas pastas: extraia o áudio, transcreva e detecte eventos (reaproveite `audio`, `transcrever` e `eventos`, numa pasta temporária `saida/_samples/<nome>/`).
2. Peça à IA uma frase (máximo 20 palavras): "por que este trecho funciona".
3. Grave em `dados/exemplos.json`: `nome`, `tamanho`, `tipo`, `falas` (até 400 letras), `eventos`, `porque`. Apague a pasta temporária.
4. Vídeo já gravado não é processado de novo. O usuário pode apagar os vídeos: o exemplo continua.
5. `notas` e `reavaliar` colocam no prompt até 8 exemplos de cada tipo, os mais novos, no máximo 3000 letras no total.
6. `main.py` processa samples novos antes do primeiro vídeo. `dados/` e `samples/` vão para o `.gitignore`.
**Teste manual:** colocar 3 clipes, rodar, abrir `dados/exemplos.json`, apagar os clipes e rodar de novo.

---
# PARTE B: interface nova

## Desenho da tela
```
+-------------------------------------------------------------------------+
| Vídeo [v]  [Processar]  etapa atual           [Exportar (N)] [Encerrar] |
+-------------+-----------------------------------+-----------------------+
| LISTA       |  PLAYER HORIZONTAL                |  PRÉVIA VERTICAL      |
| de clipes   |                                   |  9:16 com legenda     |
| filtros     |-----------------------------------|                       |
|             |  [Aprovar] [Descartar] tipo       |  título, descrição,   |
|             |  falas do trecho (clicáveis)      |  tags [copiar]        |
+-------------+-----------------------------------+-----------------------+
| VOD INTEIRO  ---[]---[]------[#]--------[]----------[]----------------- |
| ZOOM         .....|<== clipe selecionado ==>|.....  (forma de onda)     |
+-------------------------------------------------------------------------+
```
Decisões que NÃO podem mudar:
- São duas linhas do tempo. Numa live de 6 h, um clipe de 40 s tem menos de 4 pixels; só dá para esticar a borda na linha ampliada.
- A prévia toca o VOD original. Nada é renderizado antes de Exportar.
- Sem Node, sem CDN, sem framework: HTML, CSS e JavaScript puros, funcionando sem internet.
- Não mude a lógica do pipeline. O servidor chama os módulos existentes.
- Texto vindo da IA ou da transcrição entra na página com `textContent`, nunca `innerHTML`.

## PASSO 66: servidor
**Criar:** `clipador/servidor.py` (FastAPI, só em `127.0.0.1`), `clipador/web/index.html`, testes com `TestClient`. **Alterar:** `requirements.txt` (`fastapi`, `uvicorn`), CI (`fastapi`, `uvicorn`, `httpx`).
1. `GET /api/videos`: nome, duração, etapa, quantidade de cortes.
2. `GET /api/videos/{nome}/cortes` e `/transcricao`.
3. `PATCH /api/videos/{nome}/cortes/{id}`: `inicio`, `fim`, `status`, `categoria`, `titulo`, `descricao`, `tags`, `motivo_descarte`, `motivo_texto`.
4. `POST` (corte manual) e `DELETE` (só corte manual).
5. Validar: `0 <= inicio < fim <= duração`, entre 3 e 180 s. Gravar com `salvar_json`, um pedido por vez (`threading.Lock`).
6. Ao mudar os tempos: `ajustado_manualmente`, `inicio_ia`, `fim_ia`, como hoje. Ao mudar textos: `textos_editados`.
7. `{nome}` só pode ser um arquivo que existe em `videos/`.

## PASSO 67: vídeo no navegador
1. `GET /api/videos/{nome}/midia` com `FileResponse` (precisa responder a `Range`, para pular no vídeo).
2. Se o codec não for H.264 com AAC em MP4, gere uma vez `saida/<nome>/proxy.mp4` (720p, com o filtro de áudio do Passo 64) e sirva esse.
3. `GET /api/videos/{nome}/onda`: um pico a cada 0,1 s, calculado do `audio.wav`, salvo em `picos.json`.
**Teste:** pedido com `Range` devolve status 206.

## PASSO 68: layout e lista
**Criar:** `web/app.js`, `web/estilo.css`.
1. Tema escuro, três colunas e linha do tempo embaixo, como no desenho.
2. Cada item da lista: título (ou motivo), horário no VOD, duração, nota, tipo e cor do estado (cinza pendente, verde aprovado, vermelho descartado).
3. Filtros por estado e tipo; ordenar por horário ou nota; contador de pendentes.
4. Clicar num item leva o player ao início do clipe; a reprodução para no fim dele.
**Teste manual.**

## PASSO 69: prévia vertical
1. Um `<canvas>` 9:16 desenhado a partir do MESMO `<video>` do player (não crie um segundo vídeo; assim nunca há atraso entre os dois).
2. Fundo: o quadro ampliado e desfocado. Frente: o quadro inteiro centralizado (igual ao `FILTRO_VERTICAL`).
3. Legendas com as regras de `legendas.py`: maiúsculas, mesmos grupos, palavra atual em amarelo. O servidor entrega os grupos prontos (reaproveite `_agrupar`).
**Teste manual:** parar o vídeo numa palavra e conferir o destaque.

## PASSO 70: linha do tempo do VOD inteiro
1. Canvas próprio com todos os clipes como blocos coloridos pelo estado.
2. Clicar num bloco seleciona o clipe; clicar fora move o player.
3. Um retângulo mostra o trecho que a linha ampliada está vendo.

## PASSO 71: linha ampliada com arrastar e esticar
1. Mostra o clipe selecionado com folga dos dois lados, a forma de onda, as falas e as marcas de RISADA e GRITO.
2. Arrastar a borda muda início ou fim; arrastar o meio move o clipe. O player acompanha enquanto arrasta.
3. A borda encaixa em pausas de fala (até 0,3 s). Com Alt, sem encaixe.
4. Roda do mouse dá zoom. Salve só ao soltar.
5. Ctrl+Z desfaz a última alteração de tempo ou estado. Botão "Voltar aos tempos da IA".
6. Botão "Novo clipe": arrastar numa área vazia cria um corte manual.
**Teste manual:** esticar, fechar, abrir de novo e conferir que ficou salvo.

## PASSO 72: decisão, falas, textos e atalhos
1. Aprovar, Descartar (motivos atuais, "outro" abre caixa de texto), tipo, e avançar para o próximo pendente.
2. Clicar numa fala leva o player até ela; "Começar aqui" e "Terminar aqui" ajustam o clipe.
3. Duplo clique numa fala corrige o texto (mesma regra de `salvar_texto`).
4. Título, descrição e tags salvam sozinhos ao sair do campo. Botões Copiar e Gerar textos.
5. Atalhos: Espaço toca, A aprova, D descarta, I marca início, O marca fim, setas cima/baixo trocam de clipe, setas lado andam 1 s. Ignorar ao digitar em campo.

## PASSO 73: processar
1. Botão Processar roda `main.py` com a saída direto em `processamento.log`; uma thread espera o fim.
2. A tela mostra a etapa atual e, em "Avançado", as últimas 300 linhas. Fechar a janela não trava o processo.
3. Durante o processamento, o vídeo fica só para leitura.
4. Aviso claro se o Ollama estiver fechado ou o modelo faltar.

## PASSO 74: exportar
1. Exportar renderiza só os aprovados: `cortar_um`, vertical com legenda e `.txt`, em `saida/<nome>/prontos/`.
2. Barra "3 de 12", erro por clipe sem parar os outros, botão "Abrir pasta".
3. Em `legendas.py`, crie `gerar_uma` e use em `executar`.
4. O compilado fica como opção secundária.

## PASSO 75: janela própria
1. `python -m clipador.janela`: sobe o servidor numa porta livre e abre com `pywebview`; se falhar, abre no navegador.
2. Fechar a janela ou Encerrar mata o servidor, o `main.py` e os `ffmpeg`.
3. `Clipador.bat` abre a janela nova.
4. Só apague `app.py`, `revisar.py` (e o Gradio) depois que o usuário disser que a nova está boa. Mova para outro módulo as funções que a nova usa.
