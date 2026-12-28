# Clipador: correções e melhorias (Passos 42 a 56) — versão 2

Esta versão substitui a anterior. (M1) a (M14) são os pedidos obrigatórios do dono do projeto.

## Regras
1. Faça UM passo por vez, na ordem. Não pule passos.
2. Antes de editar um arquivo, leia o arquivo inteiro.
3. Mude só o que o passo pede. Não refatore outras coisas.
4. Ao terminar cada passo: `python -m pytest` tem que passar. Depois `git add -A` e `git commit -m "PassoNN"`.
5. Cortes já salvos sem os campos novos têm que continuar abrindo (use `.get()` com valor padrão).
6. Se o código não bater com o que está escrito aqui, PARE e pergunte.
7. Onde houver "Teste manual", peça para o usuário testar e espere a resposta.

---
# BLOCO A: consertos rápidos

## PASSO 42 (M8, M9, M3): app e revisão
**Alterar:** `clipador/app.py`, `clipador/revisar.py`.
**Por quê:** "Atualizar lista" dá erro, o filtro aceita nota negativa e nada abre no navegador.
1. `gr.Update(` → `gr.update(`.
2. `filtro_nota = gr.Number(value=0, minimum=0, maximum=10, ...)`. Na função `filtrar`, trate vazio como 0.
3. `launch(inbrowser=True)` no app e na revisão. Isso abre o navegador padrão.
4. No app, guarde um dicionário `video -> (processo, porta)` das revisões abertas. Escolha uma porta livre e passe em `GRADIO_SERVER_PORT`. Se a revisão desse vídeo já está aberta, não inicie outra: chame `webbrowser.open` no endereço dela.
**Teste manual:** clicar em Atualizar lista e em Abrir revisão duas vezes.

## PASSO 43: atalhos A e D
**Alterar:** `clipador/revisar.py`.
**Por quê:** botão com `visible=False` não existe na página, então o atalho não clica em nada.
1. Apague `botao_aprovar_tecla`, `botao_descartar_tecla` e os `.click` deles.
2. Coloque `elem_id="atalho-aprovar"` no botão visível "Aprovar" e `elem_id="atalho-descartar"` no botão visível "Descartar".

## PASSO 44 (M4): "Refazer clipe"
**Alterar:** `clipador/revisar.py`, `clipador/miniatura.py`, testes.
**Por quê:** sem mudar os tempos, o clipe sai igual e parece que nada aconteceu. A miniatura e o vertical continuam velhos. Além disso, o arredondamento da tela marca o corte como "ajustado na mão" mesmo sem ajuste.
1. Compare os tempos com tolerância: mudou só se `abs(novo - antigo) > 0.05`. Se não mudou, mantenha os tempos originais e avise "Os tempos não mudaram. Altere Início ou Fim.", mas gere o clipe se o arquivo não existir.
2. Capture também `OSError` e `RuntimeError`, mostrando o erro em `gr.Warning`.
3. Em `miniatura.py`, crie `gerar_uma(video, pasta, corte)` e use em `executar`. Chame após refazer.
4. Após refazer, apague `verticais/corte_XXX.mp4` desse corte e avise "Clique em Gerar legendas para atualizar o vertical".
5. O aviso mostra a duração antes e depois.
6. Na primeira vez que os tempos mudarem, grave `inicio_ia` e `fim_ia` com os valores originais.

## PASSO 45 (M13): botão "Salvar texto"
**Alterar:** `clipador/revisar.py`.
**Por quê:** o botão serve para corrigir palavra que a transcrição errou, antes das legendas, mas a tela não explica isso.
1. Renomeie para "Salvar correção da legenda".
2. No `label` da caixa: "Falas: se alguma palavra saiu errada, corrija aqui. Não mude os tempos entre colchetes."
3. Sem mudança: "Você não alterou o texto." Com mudança: "Salvo. Clique em Gerar legendas para aplicar."

## PASSO 46 (M12): legendas em maiúsculas
**Alterar:** `clipador/legendas.py`, `config.py`, `tests/test_legendas.py`.
**Por quê:** maiúsculas e minúsculas misturadas confundem; vídeos curtos usam tudo maiúsculo.
1. Aplique `.upper()` em cada PALAVRA (nunca no texto com as tags de cor).
2. `LETRAS_POR_LINHA = 22`: abra um grupo novo se a próxima palavra passar desse total.

## PASSO 47 (M11): dessincronia no compilado
**Alterar:** `clipador/compilar.py`.
**Por quê:** juntar partes em AAC com `-c copy` acumula um pequeno atraso a cada corte (medido: 0,08 s em 10 cortes).
1. Gere as partes como `unificados/parte_XXX.mkv`, com áudio `-c:a pcm_s16le -ar 48000 -ac 2`.
2. Na junção, use `-c:v copy -c:a aac -b:a 192k`.
3. Não mude `cortar.py` nem os filtros por adivinhação. Se um clipe solto estiver dessincronizado, PARE e peça ao usuário a saída de:
   `ffprobe -v error -show_entries stream=codec_type,start_time,duration,r_frame_rate,avg_frame_rate -of compact "videos\NOME.mp4"`

---
# BLOCO B: confiabilidade

## PASSO 48 (M1): conferir o Ollama antes de começar
**Alterar:** `main.py`, `diagnostico.py`, `clipador/app.py`.
**Por quê:** hoje ele transcreve por muito tempo e só então descobre que o Ollama está fechado.
1. Em `main.py`, ANTES da primeira etapa (uma vez só, mesmo em lote): se falta alguma etapa entre `notas`, `reavaliar` e `textos`, chame `checar_ollama()` e `checar_modelo()`. Se der FALHA, mostre "Abra o Ollama e tente de novo" (ou o `ollama pull`) e saia com código 1, sem processar.
2. Em `checar_modelo`, exija o nome exato (`qwen3:4b` não vale para `qwen3:8b`).
3. No app, mostre essa mensagem em `gr.Warning`.
**Teste manual:** fechar o Ollama e clicar em Processar.

## PASSO 49: a segunda passada e o ranking
**Alterar:** `clipador/reavaliar.py`, `clipador/selecionar.py`, testes.
**Por quê:** a IA não sabe quais linhas são o trecho, e quem não é reavaliado passa na frente porque mantém a nota antiga.
1. `_contexto` recebe também os eventos. Linhas que cruzam o trecho começam com `>> `. Inclua `*RISADA*` e `*GRITO*` em ordem de tempo.
2. No PROMPT: "Avalie SOMENTE as linhas que começam com >>. As outras são contexto."
3. No começo de `executar`, apague `nota_final`, as notas da segunda passada e `fora_do_top`. Marque `fora_do_top: true` em quem não está nos `TOP_REAVALIAR`.
4. `selecionar` ignora `fora_do_top` quando `SEGUNDA_PASSADA` é True.

## PASSO 50 (M2, M6): engraçado ou interessante
**Alterar:** `notas.py`, `reavaliar.py`, `selecionar.py`, `revisar.py`, `avaliacao.py`, `config.py`, testes.
**Por quê:** um trecho sem graça pode ter uma dica do jogo ou uma boa história, que também gera engajamento.
1. Em `notas.py`, `Trecho` ganha `categoria: Literal["engracado", "interessante"]`. No prompt: "engracado: reações, erros, zoeira. interessante: dica do jogo, história com começo e fim, opinião que gera conversa. A nota mede a força do trecho dentro da categoria."
2. Salve `categoria` em `candidatos.json` e copie em `selecionar` para `cortes.json`.
3. Em `reavaliar.py`, troque `graca` por `valor` ("o quanto o trecho é bom dentro da categoria dele") e envie a categoria. `nota_final = round(0.6*valor + 0.2*faz_sentido + 0.2*preparacao, 1)`.
4. Na revisão, um `gr.Radio` "Tipo" (engraçado / interessante), preenchido com a categoria da IA. Aprovar salva o valor escolhido.
5. Motivos de descarte: acrescente "desinteressante" (mantenha "sem graça").
6. `avaliacao.py` mostra aprovados e descartados por categoria.
**Teste:** valor 2, sentido 9, preparação 9 dá 4.8.

## PASSO 51 (M5): motivo "outro" digitado
**Alterar:** `clipador/revisar.py`.
**Por quê:** "outro" sozinho não ensina nada.
1. Caixa "Qual motivo?", visível só quando o motivo é "outro".
2. Grave o texto em `motivo_texto`, sem mudar `motivo_descarte`.
3. Ao aprovar, remova os dois campos. Após cada avaliação, limpe o motivo e a caixa.

## PASSO 52: não perder trabalho ao refazer
**Alterar:** `main.py` (`_herdar_status`), `clipador/notas.py`, testes.
**Por quê:** corte manual some se a IA sugerir um trecho dentro dele, e motivos e categoria se perdem.
1. Antigos com `origem == "manual"` não entram no casamento e são SEMPRE copiados. Corte novo que se sobrepõe em mais de 50% a um manual aprovado é removido.
2. Quando houver casamento, herde também `categoria`, `motivo_descarte`, `motivo_texto`, `inicio_ia`, `fim_ia` e, se `textos_editados`, `titulo`, `descricao`, `tags` e `textos_editados`.
3. Nos exemplos de humor, não use o próprio vídeo que está sendo processado, e separe os exemplos por categoria.

## PASSO 53: corte manual e uso ao mesmo tempo
**Alterar:** `clipador/revisar.py`, `clipador/app.py`.
**Por quê:** o manual não gera clipe e aceita fim maior que o vídeo. Avaliar durante o processamento pode apagar avaliações.
1. Recuse `fim` maior que a duração do vídeo. Gere o clipe na hora; se falhar, não adicione o corte.
2. O app guarda quais vídeos estão processando (remova num `finally`) e recusa abrir a revisão deles.

---
# BLOCO C: uso no dia a dia

## PASSO 54 (M10): título, descrição e tags na tela
**Alterar:** `clipador/revisar.py`, `clipador/textos.py`.
**Por quê:** a IA já gera os textos, mas eles só ficam escondidos no `cortes.json`.
1. Na revisão: campos Título, Descrição e Tags (com botão de copiar) e o botão "Salvar publicação", que grava e marca `textos_editados: true`.
2. Botão "Gerar textos" para o corte atual (cortes manuais não têm). Avise se o Ollama estiver fechado.
3. Sempre que os textos forem salvos ou gerados, grave `clipes/corte_XXX.txt` com título, descrição e `#tags`.
4. `textos.py` não sobrescreve corte com `textos_editados`.

## PASSO 55 (M7, M14): log avançado e encerrar
**Alterar:** `main.py`, `clipador/app.py`, `clipador/revisar.py`, `Clipador.bat`.
**Por quê:** hoje os detalhes das etapas que dão certo são jogados fora, e só Ctrl+C fecha o programa.
1. `_rodar_etapa`: use `Popen`, leia o stderr linha a linha, repasse ao terminal e guarde as últimas 30 para o caso de erro.
2. No app, passe `PYTHONUNBUFFERED="1"` no `env`. Grave o log completo em `saida/<video>/processamento.log`.
3. A caixa principal mostra só etapas, avisos e erros em linguagem simples. O log cru fica num `gr.Accordion("Avançado", open=False)`.
4. Botão "Encerrar Clipador" no app e "Fechar revisão" na revisão. O do app pede confirmação se houver processamento, encerra os processos filhos (no Windows: `taskkill /PID <pid> /T /F`) e depois chama `os._exit(0)` com 1 s de atraso.
5. No `.bat`, troque `pause` por `if errorlevel 1 pause`.
**Teste manual:** encerrar no meio de um processamento e conferir no Gerenciador de Tarefas que não sobrou `python` nem `ffmpeg`.

## PASSO 56: acabamento
**Por quê:** pequenas falhas que ainda podem interromper o processamento.
1. `eventos` cruzando a borda do bloco também entram (`ev.fim > inicio_bloco` e `ev.inicio < fim_bloco`).
2. Mova `_args_codec` para `util.py` e use em `cortar`, `legendas` e `compilar`. `tem_nvenc` deve testar a GPU de verdade (codificar 1 quadro com `h264_nvenc`), não só listar o encoder.
3. `legendas.executar` apaga `verticais/corte_*.mp4` antes de gerar.
4. Miniatura: se a fonte não existir, use `ImageFont.load_default(64)`; erro em um corte não para os outros.
5. Se `MODELO_WHISPER`, `IDIOMA`, `VOCABULARIO` ou `FAIXAS_AUDIO` mudaram desde a transcrição (grave em `config_usada.json`), avise para usar `--refazer audio`.
6. O CI instala `pytest numpy pydantic ollama gradio pysubs2`.
