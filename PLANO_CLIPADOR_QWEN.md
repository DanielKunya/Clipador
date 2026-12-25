# CLIPADOR DE VÍDEOS: plano de execução para o Qwen

## 0. REGRAS (valem em TODOS os passos)

1. Faça SOMENTE o passo que o usuário pedir. Não adiante passos.
2. Entregue cada arquivo COMPLETO, do primeiro import à última linha. Nunca escreva "...", "resto igual" ou "implemente aqui".
3. Não troque bibliotecas, nomes de arquivos, nomes de funções nem nomes de campos.
4. Não invente funções de bibliotecas. Se não tiver certeza, diga "NÃO TENHO CERTEZA" e explique a dúvida.
5. Sistema: Windows. Linguagem: Python 3.11. Placa: RTX 4060 (8 GB).
6. Tudo roda local. Proibido usar API paga ou chave de API.
7. Use `pathlib.Path` para caminhos e `encoding="utf-8"` em todo arquivo de texto.
8. Chame programas externos com `subprocess.run([lista, de, argumentos], check=True)`. Nunca use `shell=True`.
9. Todo tempo é em SEGUNDOS, número decimal (`float`).
10. Ao terminar, mostre: (a) os arquivos, (b) o comando de teste, (c) o resultado esperado. Depois escreva `PASSO CONCLUÍDO` e PARE.
11. Se o usuário colar um erro, corrija só a causa do erro. Não reescreva o que já funciona.

## 1. ESTRUTURA DO PROJETO

```
clipador/
  requirements.txt
  config.py
  main.py
  clipador/
    __init__.py
    util.py
    audio.py
    transcrever.py
    notas.py
    selecionar.py
    cortar.py
    eventos.py
    revisar.py
    textos.py
    miniatura.py
    legendas.py
    compilar.py
  videos/      (vídeos de entrada)
  saida/       (um subdiretório por vídeo)
```

Cada módulo de etapa tem a função `executar(video: Path, pasta: Path) -> None` e pode ser chamado sozinho:

```
python -m clipador.<modulo> "videos\teste.mp4"
```

`pasta` é `saida/<nome do vídeo sem extensão>/`.

## 2. FORMATO DOS DADOS (não mudar)

`audio.wav`: mono, 16000 Hz, PCM 16 bits.

`transcricao.json`
```json
{"duracao": 1800.0, "segmentos": [
  {"inicio": 12.3, "fim": 15.1, "texto": "olha isso",
   "palavras": [{"inicio": 12.3, "fim": 12.6, "palavra": "olha"}]}
]}
```

`eventos.json` (só existe a partir do Passo 7)
```json
[{"inicio": 14.0, "fim": 15.4, "tipo": "RISADA"},
 {"inicio": 30.0, "fim": 31.0, "tipo": "GRITO"}]
```

`candidatos.json` (saída da IA)
```json
[{"inicio": 754.2, "fim": 781.0, "nota": 8, "motivo": "queda inesperada"}]
```

`cortes.json` (lista final)
```json
[{"id": 1, "inicio": 749.2, "fim": 784.0, "nota": 8, "motivo": "queda inesperada",
  "status": "pendente", "arquivo": null, "titulo": null, "descricao": null, "tags": []}]
```
`status` é `"pendente"`, `"aprovado"` ou `"descartado"`.

---

## PASSO 1: ambiente, configuração e utilidades

**Criar:** `requirements.txt`, `config.py`, `clipador/__init__.py` (vazio), `clipador/util.py`.

`requirements.txt`:
```
faster-whisper
nvidia-cublas-cu12
nvidia-cudnn-cu12==9.*
ollama
pydantic
```

`config.py` (constantes, exatamente estes nomes):
```python
MODELO_WHISPER = "large-v3-turbo"
MODELO_IA = "qwen3:8b"
IDIOMA = "pt"
BLOCO_SEGUNDOS = 240
SOBREPOSICAO_SEGUNDOS = 30
FOLGA_ANTES = 5.0
FOLGA_DEPOIS = 3.0
NOTA_MINIMA = 6
MAX_CORTES = 15
```

`util.py` com:
- `pasta_do_video(video: Path) -> Path`: cria e devolve `saida/<video.stem>/`.
- `ler_json(caminho: Path)` e `salvar_json(caminho: Path, dados)`. `salvar_json` usa `ensure_ascii=False, indent=2`, grava em `.tmp` e depois faz `replace`.
- `duracao(video: Path) -> float`: usa `ffprobe -v error -show_entries format=duration -of csv=p=0`.
- `cli(executar)`: lê `sys.argv[1]`, confere se o arquivo existe e chama `executar(video, pasta_do_video(video))`.

**Comandos de preparação** (o usuário executa no PowerShell):
```
winget install Gyan.FFmpeg
winget install Ollama.Ollama
ollama pull qwen3:8b
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Teste:** `python -c "from clipador import util; print('ok')"`
**Esperado:** `ok`. Além disso, `ffmpeg -version` e `ollama list` funcionam.

## PASSO 2: extrair áudio

**Criar:** `clipador/audio.py`.

1. Se `pasta/audio.wav` existir, não faça nada.
2. Execute: `ffmpeg -y -i <video> -vn -map 0:a:0 -ac 1 -ar 16000 -c:a pcm_s16le <pasta>/audio.tmp.wav`
3. Renomeie `audio.tmp.wav` para `audio.wav`.
4. No fim do arquivo: `if __name__ == "__main__": cli(executar)`. Faça o mesmo em todos os módulos de etapa.

**Teste:** `python -m clipador.audio "videos\teste.mp4"`
**Esperado:** existe `saida\teste\audio.wav`.

## PASSO 3: transcrever

**Criar:** `clipador/transcrever.py`.

1. Se `transcricao.json` existir, não faça nada.
2. ANTES de importar `faster_whisper`, adicione ao `os.environ["PATH"]` as pastas `nvidia/cublas/bin` e `nvidia/cudnn/bin` de dentro do `site-packages` (use `sysconfig.get_paths()["purelib"]`).
3. Código central:
```python
modelo = WhisperModel(config.MODELO_WHISPER, device="cuda", compute_type="int8_float16")
segmentos, info = modelo.transcribe(str(pasta / "audio.wav"), language=config.IDIOMA,
                                    vad_filter=True, word_timestamps=True)
```
4. `segmentos` é um gerador: percorra com `for`. Cada item tem `.start`, `.end`, `.text`, `.words`; cada palavra tem `.start`, `.end`, `.word`.
5. Salve no formato de `transcricao.json`, com `duracao = info.duration`.

**Teste:** `python -m clipador.transcrever "videos\teste.mp4"`
**Esperado:** `transcricao.json` com frases em português e tempos crescentes.

## PASSO 4: a IA dá notas

**Criar:** `clipador/notas.py`.

1. Divida em blocos de `BLOCO_SEGUNDOS`; cada bloco começa `BLOCO_SEGUNDOS - SOBREPOSICAO_SEGUNDOS` depois do anterior.
2. Cada segmento vira uma linha: `[754.2-757.0] texto`.
3. Se `eventos.json` existir, intercale por ordem de tempo linhas como `[755.0-756.0] *RISADA*`.
4. Pule blocos sem fala.
5. Modelos:
```python
class Trecho(BaseModel):
    inicio: float
    fim: float
    nota: int
    motivo: str

class Resposta(BaseModel):
    trechos: list[Trecho]
```
6. Chamada:
```python
r = ollama.chat(model=config.MODELO_IA,
    messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content": bloco}],
    format=Resposta.model_json_schema(), think=False,
    options={"temperature": 0.2, "num_ctx": 8192})
resposta = Resposta.model_validate_json(r.message.content)
```
7. `PROMPT` (copiar exatamente):
```
Você seleciona momentos engraçados de um vídeo. Cada linha tem [inicio-fim] em segundos.
Procure: reações exageradas, quedas e erros inesperados, zoeira entre pessoas, respostas absurdas, *RISADA* e *GRITO*.
Cada trecho deve incluir a preparação e o desfecho e durar entre 10 e 60 segundos.
Use somente tempos que aparecem nas linhas.
Nota: 0-3 sem graça, 4-5 fraco, 6-7 bom, 8-10 muito engraçado.
Se nada for engraçado, devolva a lista vazia. O motivo deve ter no máximo 15 palavras.
```
8. Descarte trechos com `fim <= inicio`, fora do bloco, com duração menor que 5 s ou maior que 90 s, ou nota fora de 0 a 10.
9. Se a resposta for inválida, tente mais 2 vezes. Depois pule o bloco e avise no terminal.
10. Salve `candidatos.json`. No fim, chame `ollama.generate(model=config.MODELO_IA, keep_alive=0)` para liberar a placa.

**Teste:** `python -m clipador.notas "videos\teste.mp4"`
**Esperado:** `candidatos.json` válido.

## PASSO 5: escolher os cortes (sem IA)

**Criar:** `clipador/selecionar.py`.

1. Mantenha só `nota >= NOTA_MINIMA`.
2. Aplique a folga: `inicio = max(0, inicio - FOLGA_ANTES)`; `fim = min(duracao, fim + FOLGA_DEPOIS)`.
3. Se o `inicio` ou o `fim` cair no meio de um segmento de fala, mova para o começo ou o fim desse segmento.
4. Ordene por nota, da maior para a menor.
5. Aceite um trecho só se `sobreposicao / menor_duracao <= 0.5` em relação a TODOS os já aceitos.
6. Pare em `MAX_CORTES`. Ordene por `inicio`, numere `id` a partir de 1 e salve `cortes.json`.
7. Imprima no terminal: id, início e fim em `HH:MM:SS`, nota e motivo.

**Criar também** em `tests/test_selecionar.py` 3 testes com `pytest`: folga não fica negativa; repetido é removido; nota baixa é removida.
**Teste:** `pip install pytest` e `python -m pytest`
**Esperado:** 3 testes passam.

## PASSO 6: main, corte e volume

**Criar:** `clipador/cortar.py` e `main.py`.

`cortar.py`, para cada corte sem status `"descartado"`:
```
ffmpeg -y -ss INICIO -i VIDEO -t DURACAO -map 0:v:0 -map 0:a:0
  -c:v h264_nvenc -preset p5 -cq 23 -pix_fmt yuv420p
  -af loudnorm=I=-14:TP=-1.5:LRA=11 -ar 48000 -c:a aac -b:a 192k
  <pasta>/clipes/corte_001.mp4
```
Grave o caminho no campo `arquivo` de `cortes.json`.

`main.py`: recebe um vídeo e roda, nesta ordem, cada etapa como processo separado (isso libera a memória da placa): `audio`, `transcrever`, `notas`, `selecionar`, `cortar`.
Use `subprocess.run([sys.executable, "-m", f"clipador.{etapa}", str(video)], check=True)`.
Se `cortes.json` já existir, pule `selecionar` para não apagar aprovações.

**Teste:** `python main.py "videos\teste.mp4"`
**Esperado:** clipes em `saida\teste\clipes\` que tocam com som.

## PASSO 7: risadas e gritos

**Criar:** `clipador/eventos.py`. **Adicionar ao requirements:** `librosa`, `numpy`, `tensorflow`, `tensorflow-hub`, `setuptools<81`.

1. Carregue com `librosa.load(wav, sr=16000, mono=True)`. Processe em pedaços de 60 s para não encher a memória.
2. YAMNet: `modelo = hub.load("https://tfhub.dev/google/yamnet/1")`; `scores, _, _ = modelo(pedaco)`. Cada linha de `scores` avança 0,48 s e cobre 0,96 s.
3. Leia os nomes das classes do CSV em `modelo.class_map_path().numpy()`, coluna `display_name`.
4. RISADA: maior pontuação entre `Laughter`, `Giggle`, `Snicker`, `Belly laugh`, `Chuckle, chortle` >= 0.3.
5. GRITO: `librosa.feature.rms` acima de média + 2,5 desvios padrão do vídeo inteiro.
6. Una eventos do mesmo tipo separados por menos de 1 s. Salve `eventos.json`.
7. Em `main.py`, coloque `eventos` entre `transcrever` e `notas`.

**Teste:** `python -m clipador.eventos "videos\teste.mp4"`
**Esperado:** há um evento `RISADA` onde o usuário sabe que houve risada. Apague `candidatos.json` e `cortes.json` e rode `main.py` de novo.

## PASSO 8: tela de revisão

**Criar:** `clipador/revisar.py`. **Adicionar:** `gradio`.

Tela com `gr.Blocks`: lista (`gr.Dropdown`) dos cortes, `gr.Video`, nota e motivo, botões `Aprovar` e `Descartar`. Cada clique salva `status` em `cortes.json` na hora. Abrir com `demo.launch()`, sem `share=True`.

**Teste:** `python -m clipador.revisar "videos\teste.mp4"`
**Esperado:** o status continua salvo depois de fechar e abrir.

## PASSO 9: título, descrição e tags

**Criar:** `clipador/textos.py`.

Para cada corte não descartado, envie à IA somente as falas entre `inicio` e `fim`. Use saída estruturada como no Passo 4, com o modelo `titulo: str`, `descricao: str`, `tags: list[str]`. Regras no prompt: português do Brasil; título com até 60 caracteres; descrição com até 2 frases; 5 a 8 tags; não inventar fatos que não estão nas falas. Grave em `cortes.json`. No fim, libere o modelo com `keep_alive=0`. Adicione `textos` ao `main.py`, depois de `cortar`.

**Teste e esperado:** todo corte tem `titulo`, `descricao` e `tags`.

## PASSO 10: miniatura

**Criar:** `clipador/miniatura.py`. **Adicionar:** `opencv-python`, `Pillow`.

1. Extraia 10 quadros espaçados entre `inicio` e `fim` com `ffmpeg -ss T -i VIDEO -frames:v 1 quadro.png`.
2. Leia com `cv2.imdecode(np.fromfile(caminho, np.uint8), cv2.IMREAD_COLOR)` (funciona com acentos no Windows).
3. Descarte quadros com brilho médio < 40. Entre os restantes, escolha o maior `cv2.Laplacian(cinza, cv2.CV_64F).var()`. Se todos forem escuros, use o do meio.
4. Com Pillow, redimensione para 1280x720 sem distorcer (`ImageOps.fit`), escreva o título com `C:/Windows/Fonts/impact.ttf`, branco, `stroke_width=6`, contorno preto, quebrando em até 2 linhas.
5. Salve `clipes/corte_001.jpg`. Adicione ao `main.py` depois de `textos`.

**Teste e esperado:** um `.jpg` nítido e com texto legível por corte.

## PASSO 11: legendas e formato vertical

**Criar:** `clipador/legendas.py`. **Adicionar:** `pysubs2`.

1. Para cada corte APROVADO, pegue as palavras entre `inicio` e `fim` e subtraia `inicio` de cada tempo.
2. Agrupe de 4 em 4 palavras. Crie um `.ass` com `PlayResX=1080`, `PlayResY=1920`, fonte Arial 80, contorno 4, alinhamento embaixo ao centro, `marginv=350`.
3. Gere o vídeo vertical a partir do clipe já cortado:
```
-filter_complex "[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[bg];[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,subtitles=legenda.ass[v]"
-map "[v]" -map 0:a -c:v h264_nvenc -cq 23 -pix_fmt yuv420p -c:a copy
```
4. Rode o ffmpeg com `cwd` na pasta da legenda e use só o nome `legenda.ass` no filtro. Os caminhos de entrada e saída devem ser absolutos (`.resolve()`).
5. Salve em `verticais/corte_001.mp4`.

**Teste e esperado:** vídeo 1080x1920 com legenda sincronizada.

## PASSO 12: compilado

**Criar:** `clipador/compilar.py`.

1. Pegue os APROVADOS, em ordem de `inicio`. Se não houver, avise e saia.
2. Recodifique cada um para o mesmo formato:
`-vf scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,setsar=1 -c:v h264_nvenc -cq 23 -pix_fmt yuv420p -c:a aac -ar 48000 -ac 2`
3. Crie `lista.txt` com linhas `file 'nome.mp4'` e junte: `ffmpeg -y -f concat -safe 0 -i lista.txt -c copy compilado.mp4`

**Teste e esperado:** um `compilado.mp4` sem travar nas emendas.

## PASSO 13: pasta inteira durante a noite

**Alterar:** `main.py`.

Se o argumento for uma pasta, processe todos os `.mp4`, `.mkv` e `.mov`. Pule vídeos que já têm o arquivo `pasta/concluido.txt`. Crie esse arquivo só quando todas as etapas terminarem. Use `try/except` por vídeo e `logging` em `saida/log.txt`: um erro não pode parar os outros. Ensine o usuário a agendar no Agendador de Tarefas do Windows.

**Teste e esperado:** rodar duas vezes; na segunda, todos são pulados.

## PASSO 14: aprender o humor do usuário

**Alterar:** `clipador/notas.py`.

1. Leia todos os `saida/*/cortes.json`.
2. Pegue até 5 aprovados e 5 descartados mais recentes, com o motivo e até 200 caracteres das falas.
3. Acrescente ao fim do `PROMPT`: `O usuário GOSTOU de:` e `O usuário NÃO GOSTOU de:`, com esses exemplos.
4. Se não houver exemplos, use o `PROMPT` original.

Não treine nenhum modelo.

**Teste e esperado:** imprimir o prompt e ver os exemplos.

---

## PROGRESSO

- [x] Passo 1: ambiente, configuração e utilidades
- [x] Passo 2: extrair áudio
- [x] Passo 3: transcrever
- [x] Passo 4: a IA dá notas
- [x] Passo 5: escolher os cortes (pytest)
- [x] Passo 6: main, corte e volume
- [x] Passo 7: risadas e gritos
- [x] Passo 8: tela de revisão (Gradio)
- [x] Passo 9: títulos, descrições e tags
- [x] Passo 10: miniaturas
- [x] Passo 11: legendas e verticais
- [x] Passo 12: compilado
- [x] Passo 13: pasta inteira
- [x] Passo 14: humor do usuário
