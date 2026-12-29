MODELO_WHISPER = "large-v3-turbo"
MODELO_IA = "qwen3:8b"
IDIOMA = "pt"
# Passo 33: faixas de áudio do vídeo a usar (ex.: [0] ou [1, 2] quando o OBS
# grava vozes em faixas separadas). Com mais de uma, mistura com amix e loudnorm.
FAIXAS_AUDIO = [0]
BLOCO_SEGUNDOS = 240
SOBREPOSICAO_SEGUNDOS = 30
FOLGA_ANTES = 5.0
FOLGA_DEPOIS = 3.0
NOTA_MINIMA = 6
# Passo 62: quantidade de cortes proporcional à duração do vídeo.
CORTES_POR_HORA = 10       # clipes por hora de vídeo
MAX_CORTES_MINIMO = 15     # piso para vídeos curtos
CORTE_MAXIMO = 75
# Passo 32: nomes dos amigos, do jogo, gírias etc. para guiar a transcrição.
# Vazio desliga; se preenchido, vira `initial_prompt` do faster-whisper.
VOCABULARIO = ""
# Passo 36: pausa entre palavras (em segundos) que começa um novo grupo de
# legenda; cada grupo também tem no máximo PALAVRAS_POR_LINHA palavras.
PAUSA_LEGENDA = 0.8
# Passo 46: legendas em maiúsculas; se a próxima palavra passar desse total de
# letras na linha, abre um grupo novo.
LETRAS_POR_LINHA = 22
# Passo 34: segunda passada nos finalistas (etapa `reavaliar`).
SEGUNDA_PASSADA = True
CONTEXTO_REAVALIAR = 30.0   # segundos de contexto antes e depois de cada trecho
BONUS_RISADA = 1.0
GRITO_DURACAO_MINIMA = 0.4
GRITO_UNIR_SEGUNDOS = 0.2
# Passo 31: pausas entre palavras (cortar nelas) e cauda depois da RISADA.
PAUSA_MINIMA = 0.4      # intervalo menor que isso não conta como pausa
RISADA_DEPOIS = 1.0     # segundos a mais depois do fim da RISADA