# Clipador

Corta clipes engraçados de vídeos localmente, com IA (Ollama + faster-whisper),
sem nenhum serviço pago. Tudo roda na sua máquina.

## Requisitos

- Python 3.11+
- FFmpeg no PATH
- [Ollama](https://ollama.com) com o modelo `qwen3:8b` (`ollama pull qwen3:8b`)
- GPU NVIDIA com 8 GB+ de VRAM (usa `h264_nvenc` e CUDA do faster-whisper)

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

Um vídeo:

```powershell
.\.venv\Scripts\python.exe main.py "videos\teste.mp4"
```

Uma pasta inteira (processa um por um e pula os que já terminaram):

```powershell
.\.venv\Scripts\python.exe main.py "videos"
```

A saída de cada vídeo fica em `saida\<nome-do-video>\`:

| Arquivo | Conteúdo |
| --- | --- |
| `audio.wav` | áudio extraído (16 kHz mono) |
| `transcricao.json` | transcrição com timestamps por palavra |
| `eventos.json` | eventos `RISADA` e `GRITO` detectados |
| `candidatos.json` | trechos sugeridos pela IA |
| `cortes.json` | cortes finais com status (`aprovado`/`descartado`) e textos |
| `clipes/` | clipes horizontais + miniaturas |
| `verticais/` | versões 1080x1920 com legenda |
| `compilado.mp4` | todos os aprovados em um só vídeo |
| `concluido.txt` | criado só quando todas as etapas terminam |

Etapas individuais (também dá para rodar uma por uma):

```powershell
.\.venv\Scripts\python.exe -m clipador.revisar "videos\teste.mp4"
.\.venv\Scripts\python.exe -m clipador.legendas "videos\teste.mp4"
.\.venv\Scripts\python.exe -m clipador.compilar "videos\teste.mp4"
```

Use `revisar` (tela Gradio) para aprovar ou descartar cortes antes de gerar
legendas e compilado; a IA também aprende com as suas aprovações/descartes nos
próximos vídeos.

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
main.py               orquestrador (vídeo ou pasta)
config.py             modelos e constantes
clipador/
  util.py             leitura/escrita de JSON e CLI
  audio.py            extrai áudio
  transcrever.py      faster-whisper
  eventos.py          YAMNet: RISADA / GRITO
  notas.py            IA escolhe trechos engraçados (aprende seu humor)
  selecionar.py       filtro de nota mínima e limite de cortes
  cortar.py            corte com h264_nvenc + loudnorm
  revisar.py          tela Gradio de aprovação
  textos.py           título, descrição e tags
  miniatura.py        capa com título sobreposto
  legendas.py         legendas ASS + vertical 1080x1920
  compilar.py         junta os aprovados em compilado.mp4
```