# Clipador

Corta clipes engraçados de vídeos localmente, com IA (Ollama + faster-whisper),
sem nenhum serviço pago. Tudo roda na sua máquina.

## Requisitos

- Python 3.11+
- FFmpeg no PATH
- [Ollama](https://ollama.com) com o modelo `qwen3:8b` (`ollama pull qwen3:8b`)
- GPU NVIDIA é opcional: com ela, o FFmpeg usa `h264_nvenc` e o faster-whisper
  usa CUDA; sem GPU (ou sem encoder NVENC), o corte cai para `libx264`
  automaticamente.

Para verificar se o ambiente está tudo certo, rode:

```powershell
python diagnostico.py
```

Ele checa Python, FFmpeg, ffprobe, NVENC, Ollama, o modelo, CUDA e espaço em
disco, e mostra `OK`, `AVISO` ou `FALHA` em cada item.

## Instalação

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

Para fixar as versões exatas que funcionam na sua máquina, crie uma cópia
travada — rode dentro da `.venv` ativada:

```powershell
.\.venv\Scripts\activate
python -m pip freeze > requirements-travado.txt
```

Depois é só instalar em qualquer máquina com
`pip install -r requirements-travado.txt`.

## Uso

**Jeito fácil (sem terminal):** dê dois cliques em `Clipador.bat`. Ele abre a
janela do Clipador (nativa, via `pywebview`; sem `pywebview`, cai no
navegador): escolha o vídeo no seletor do Windows — ele é registrado, nunca
copiado —, clique em **Processar** e acompanhe as etapas na tela; ao
terminar, a revisão abre no editor para aprovar/descartar e exportar. Se a
`.venv` ainda não existir, o `.bat` cria e instala tudo sozinho.

Pelo terminal, um vídeo:

```powershell
.\.venv\Scripts\python.exe main.py "videos\teste.mp4"
```

Uma pasta inteira (processa um por um e pula os que já terminaram):

```powershell
.\.venv\Scripts\python.exe main.py "videos"
```

Opções:

- `--refazer ETAPA` — refaz a etapa indicada e todas as seguintes
  (`audio`, `transcrever`, `eventos`, `notas`, `reavaliar`, `selecionar`,
  `cortar`, `textos`, `miniatura`), mesmo o vídeo já concluído.
- `--limpar` — apaga só os arquivos pesados (`audio.wav`, `quadros/` e
  `unificados/`) dos vídeos, sem processar nada. `cortes.json`, transcrição,
  clipes e marcações ficam intactos.

No fim do lote é gravado um `saida\resumo.txt` com o tempo de cada etapa, o
total de cortes e a lista de erros (com a etapa que falhou, quando houver).

A saída de cada vídeo fica em `saida\<nome-do-video>\`:

| Arquivo | Conteúdo |
| --- | --- |
| `audio.wav` | áudio extraído (16 kHz mono) |
| `transcricao.json` | transcrição com timestamps por palavra |
| `eventos.json` | eventos `RISADA` e `GRITO` detectados |
| `candidatos.json` | trechos sugeridos pela IA (com a nota da segunda passada) |
| `cortes.json` | cortes finais com status (`aprovado`/`descartado`) e textos |
| `cortes_anterior.json` | cópia dos cortes da vez anterior (a herança usa esta) |
| `progresso.json` | em que etapa cada vídeo parou (permite retomar) |
| `clipes/` | clipes horizontais + miniaturas |
| `prontos/` | exportação do editor: `corte_NNN.mp4` (vertical 1080x1920 com legenda) + `corte_NNN.txt` (título, descrição e tags) |
| `prontos/compilado.mp4` | todos os aprovados em um só vídeo vertical |
| `concluido.txt` | criado só quando todas as etapas terminam |

Etapas individuais (também dá para rodar uma por uma):

```powershell
.\.venv\Scripts\python.exe -m clipador.legendas "videos\teste.mp4"
.\.venv\Scripts\python.exe -m clipador.compilar "videos\teste.mp4"
.\.venv\Scripts\python.exe -m clipador.avaliacao
```

Na janela, a revisão acontece no **editor**: aprovar/descartar com **A**/**D**
(ou pelos botões), **espaço** pausa/continua a prévia, **Ctrl+Z** desfaz;
título, descrição e tags são editáveis; as falas podem ser corrigidas com
duplo clique; a linha do tempo mostra miniaturas e permite mover/esticar
clipes com alças (o corte gruda na borda da fala mais próxima, salvo com
**Alt**). O **Exportar** corta cada aprovado, gera a versão vertical com
legenda e o `compilado.mp4`, mostrando "N de M" e um botão **Abrir pasta** no
fim. A IA também aprende com as suas aprovações/descartes nos próximos
vídeos.

`avaliacao` mostra métricas de todos os vídeos de `saida/`: taxa de aprovação
da IA, momentos perdidos (cortes que a IA não sugeriu), % de ajuste manual e
motivos de descarte.

## Agendar para rodar durante a noite (Agendador de Tarefas)

1. Abra o **Agendador de Tarefas** do Windows e clique em
   **Criar Tarefa Básica**.
2. Nome: `Clipador`. Marque **Executar estando o usuário conectado** ou
   **Executar quer o usuário esteja conectado** (com a senha do Windows).
3. Acionador: **Diário**, por exemplo às 22:00 (ou **Semanal** no dia que preferir).
4. Ação: **Iniciar um programa**.
   - Programa: `D:\Clipador\.venv\Scripts\python.exe`
   - Adicionar argumentos: `main.py "D:\Clipador\videos"`
   - Iniciar em: `D:\Clipador`
5. Em **Condições**, desmarque **Iniciar somente se a energia estiver
   conectada** se o PC for notebook, e marque **Acordar o computador para
   executar a tarefa** se quiser que ele ligue sozinho.
6. Conclua e teste com **Executar** no botão direito da tarefa.

Cada execução pula os vídeos que já têm `saida\<nome>\concluido.txt`, então
pode rodar todos os dias sem trabalho duplicado. Os erros de cada vídeo ficam
registrados em `saida\log.txt` sem parar os demais.

## Estrutura

```
Clipador.bat          abre a janela do Clipador sem terminal (cria a .venv se preciso)
main.py               orquestrador (vídeo ou pasta)
config.py             modelos e constantes
diagnostico.py        checa o ambiente (FFmpeg, NVENC, Ollama, GPU, disco)
clipador/
  util.py             leitura/escrita de JSON, CLI e detecção de NVENC
  janela.py           janela nativa (pywebview) + servidor em porta livre
  servidor.py         API local (FastAPI): processar, revisar, exportar
  regras.py           regras compartilhadas (motivos de descarte, tolerâncias)
  audio.py            extrai áudio
  transcrever.py      faster-whisper
  eventos.py          YAMNet: RISADA / GRITO
  notas.py            IA escolhe trechos engraçados (aprende seu humor)
  reavaliar.py        segunda passada: reavalia os finalistas com mais contexto
  selecionar.py       filtro de nota mínima e limite de cortes
  cortar.py            corte com h264_nvenc (ou libx264 sem GPU) + loudnorm
  avaliacao.py        métricas de aprovação por vídeo e no total
  textos.py           título, descrição e tags
  miniatura.py        capa com título sobreposto
  legendas.py         legendas ASS + vertical 1080x1920
  compilar.py         junta os aprovados em compilado.mp4
  web/                interface (HTML/CSS/JS puro, sem CDN):
    index.html        página única (processamento + editor)
    estilo.css        visual do Clipador
    comum.js          navegação entre telas e botão "Fechar"
    processamento.js  etapas, log, falhas com retry e exportação
    editor.js         revisão: clipes, falas, timeline e atalhos
```

## Testes

Os testes não exigem GPU, Ollama nem FFmpeg — quem depende desses pacotes
(`ollama`, `pysubs2`) é pulado quando não está instalado:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

No GitHub, o workflow `.github/workflows/testes.yml` roda a suíte a cada push
instalando `pytest`, `numpy`, `pydantic`, `ollama`, `pysubs2`, `fastapi`,
`uvicorn` e `httpx`.