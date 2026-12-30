# Clipador: interface refeita do zero (Passos 76 a 86)

Substitui o arquivo anterior de Passos 76 a 83.

## Regras
1. Um passo por vez, na ordem.
2. Leia os arquivos antes de editar. Mude só o que o passo pede.
3. Ao terminar: `python -m pytest` passa. Depois `git add -A` e `git commit -m "PassoNN"`.
4. Passo de tela: abra num navegador em 1280x800 e 1920x1080, tire uma captura, confira com o desenho, peça o "Teste manual" e ESPERE.
5. As imagens de referência do usuário valem para a posição das coisas. Peça a ele que as salve em `docs/tela_processamento.png` e `docs/tela_editor.png`.

---
# PARTE A: consertos no motor (antes da tela)

## PASSO 76: um bloco com erro não derruba a live
**Alterar:** `clipador/notas.py`, testes.
1. Grave cada bloco em `notas_parciais.json` assim que terminar; ao rodar de novo, pule os prontos. `--refazer notas` apaga o arquivo.
2. A etapa só falha se mais de 20% dos blocos falharem. Abaixo disso, AVISO com os horários perdidos.
3. Imprima "bloco 12 de 100".

## PASSO 77: aprender com os motivos do usuário
**Alterar:** `servidor.py`, `notas.py`, `samples.py`, `main.py` (`_herdar_status`), `avaliacao.py`, testes.
**Por quê:** o usuário passa a escrever por que aprovou ou desaprovou. O campo `motivo` é da IA e não pode ser sobrescrito.
1. Campos novos no corte: `motivo_usuario` (texto livre, opcional, para aprovar e desaprovar) e `marcas` (lista com "engracado" e/ou "interessante").
2. Remova a exigência de `motivo_descarte` e a lista de motivos. Cortes antigos com `motivo_descarte` ou `motivo_texto` continuam valendo como `motivo_usuario`.
3. `_herdar_status` herda `motivo_usuario` e `marcas`.
4. Nos exemplos do prompt de `notas` e `reavaliar`, inclua: "Motivo do usuário: ...", as marcas e, se mudou o tamanho, "o usuário mudou a duração de 58 s para 31 s". Priorize exemplos que têm motivo.
5. `avaliacao.py` lista os motivos escritos, separados em aprovados e desaprovados.

---
# PARTE B: tela nova

## PASSO 78: apagar e recomeçar
**Apagar:** tudo em `clipador/web/` e os testes que conferem essa página. **Manter:** `servidor.py`, `janela.py` e os testes das rotas.
1. Crie `web/index.html`, `web/estilo.css`, `web/processamento.js`, `web/editor.js`, `web/comum.js`.
2. Duas telas na mesma página: `#tela-processamento` e `#tela-editor`. Só uma visível.
3. HTML, CSS e JS puros, sem CDN. Texto da IA ou do usuário só com `textContent` ou `value`.
4. Cores: fundo `#1e1e22`, barra `#16171c`, caixas `#474d59`, texto branco, botão Fechar `#6b2f30`.
5. A janela abre maximizada. Nenhuma das telas tem barra de rolagem geral.

## PASSO 79: escolher o arquivo
**Alterar:** `janela.py`, `servidor.py`.
1. Clicar no campo "Arquivo" abre o seletor do Windows (`js_api` do `pywebview`).
2. NÃO copie o vídeo (lives são enormes). Registre o caminho em `dados/videos.json` e use um `id`. O registro só é feito pelo seletor nativo: nenhuma rota HTTP aceita caminho.
3. Sem `pywebview`, mostre uma lista dos arquivos de `videos/`.
4. Ao escolher: se já tem cortes, vá para o editor; senão comece a processar sozinho (continua de onde parou).

## PASSO 80: tela de processamento
```
Clipador                                                        [Fechar]
  Arquivo [______________________________]
  Log                                        Etapa 1 - Extrair áudio      ✓
  [                                    ]     Etapa 2 - Transcrever        ◌
  [                                    ]     Etapa 3 - Detectar risadas   ○
  [                                    ]     ... até a Etapa 9
```
1. Nomes: Extrair áudio, Transcrever, Detectar risadas, Encontrar momentos, Rever os melhores, Selecionar, Cortar, Títulos e tags, Miniaturas.
2. Estados: ✓ pronta, ◌ girando = rodando, ○ esperando, ✕ vermelho = falhou.
3. A etapa 4 mostra "bloco 12 de 100".
4. O Log mostra as últimas 300 linhas e rola sozinho.
5. Se falhar: mensagem vermelha, botões "Tentar de novo" e "Copiar erro".
6. Ao terminar, vai sozinho para o editor. Zero cortes: diga "Nenhum trecho passou da nota mínima".
7. Fechar durante o processamento pede confirmação.

## PASSO 81: tela do editor
```
Nome do vídeo                                                   [Fechar]
[Clipe 1     ] |                                  | [ ] Engraçado
[00:19-00:20 ] |          VÍDEO horizontal        | [ ] Interessante
[Clipe 2     ] |                                  | [    Aprovar    ]
[...         ] | [Título do clipe               ] | [  Desaprovar   ]
               | [Descrição          ] [Tags    ] | Motivo:
               | [fala anterior                 ] | [              ]
               | [FALA ATUAL                    ] |
               | [próxima fala                  ] | [   Concluir    ]
[............ linha do tempo com miniaturas e  <  clipe  >  ............]
```
1. Esquerda 200px, direita 260px, linha do tempo 130px embaixo. O vídeo ocupa o resto, com no mínimo 320px de altura em 1280x800.
2. Lista: nome do clipe, início e fim; borda cinza, verde ou vermelha conforme o estado.
3. Engraçado e Interessante: marca um ou os dois; vêm marcados pela IA.
4. Motivo: texto livre, opcional. Aprovar ou Desaprovar salva marcas e motivo e vai ao próximo pendente.
5. Título, descrição e tags salvam ao sair do campo.
6. Falas: anterior, atual (destacada) e próxima, acompanhando o vídeo. Duplo clique corrige o texto.
7. Não coloque outros botões nem prévia vertical.
8. Atalhos sem botão: espaço toca, A aprova, D desaprova, Ctrl+Z desfaz. Ignorar ao digitar.

## PASSO 82: linha do tempo única
**Alterar:** `servidor.py`, `web/editor.js`.
1. Rota `GET /api/videos/{id}/quadro?t=SEGUNDOS`: JPG de 160px (`ffmpeg -ss t ... -frames:v 1`), em cache em `saida/<nome>/quadros_linha/`, no máximo 2 `ffmpeg` por vez.
2. Janela mostrada: do `inicio - M` ao `fim + M`, com `M = max(60, fim - inicio)` segundos. Assim sempre há espaço para esticar.
3. Fundo de miniaturas. Fora do clipe fica escurecido; o clipe fica claro, com as alças `<` e `>` de 24px.
4. Arrastar uma alça muda início ou fim, e o vídeo mostra o quadro daquele ponto. Encaixa em pausa de fala até 0,3 s (Alt desliga). Limites: 3 a 180 s.
5. A janela NÃO se move durante o arrasto. Ao soltar, salve; se a alça ficou a menos de 10% da beirada, recentralize.
6. Clicar move o vídeo. A reprodução para no fim do clipe. Guarde `inicio_ia` e `fim_ia`.
**Teste manual:** esticar um clipe 30 s para cada lado, fechar e abrir.

## PASSO 83: preparar o vídeo
1. Se não for MP4 H.264/AAC, gere o `proxy.mp4` em segundo plano com `_args_codec()` e mostre "Preparando o vídeo… X%".
2. Erro do `<video>` aparece na tela.
3. No logger `asyncio`, descarte apenas registros com `ConnectionResetError`.

## PASSO 84: Concluir
**Alterar:** `servidor.py`, `compilar.py`, `web/editor.js`.
1. Se houver pendentes: "N clipes sem decisão não serão exportados. Continuar?"
2. Para cada aprovado: cortar, gerar vertical com legenda e `.txt` em `saida/<nome>/prontos/`.
3. Depois gere `prontos/compilado.mp4` juntando os VERTICAIS (1080x1920), com o mesmo cuidado de áudio do Passo 47.
4. Mostre "3 de 12", erros por clipe sem parar os outros, e no fim "Abrir pasta".

## PASSO 85: Fechar
1. "Fechar" encerra servidor, `main.py` e `ffmpeg`. No editor, "Fechar" volta para a tela de processamento; lá, fecha o programa.

## PASSO 86: limpeza
Só depois que o usuário aprovar a tela nova: apague `app.py`, `revisar.py`, Gradio do `requirements.txt` e do CI, e atualize o README.
