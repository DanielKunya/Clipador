# Progresso das Melhorias (PASSOS 15–23) — CONCLUÍDO

> Todas as etapas de `MELHORIAS_CLIPADOR_QWEN.md` (15 a 23) foram implementadas,
> testadas e commitadas. Sessão encerrada em 26/12/2026.

## Commits (um por etapa)
- `4f28744` — PASSO 15: parar o excesso de GRITO (unir eventos a 0.2 s, duração mínima 0.4 s).
- `03c065a` — PASSO 16: retomar de onde parou (`progresso.json`, `--refazer ETAPA`, herança de status via `cortes_anterior.json`).
- `dd04180` — PASSO 17: erros de etapa visíveis (stderr utf-8 no terminal, últimas 30 linhas em `saida/log.txt`, vídeo sem áudio detectado).
- `88c4f37` — PASSO 18: limites dos cortes (`CORTE_MAXIMO = 75`, cópias dos candidatos, clamp `0 <= inicio < fim <= duracao`); pytest 6/6.
- `b86da0b` — PASSO 19: `avaliado_em` nas avaliações, `_exemplos_humor` ordenado por data, pulo de corte sem clipe.
- `1dea282` — PASSO 20: `cortar_um` com validação de tempos + tela de revisão completa em `revisar.py`.
- `16dffaf` — PASSO 21: `huggingface-hub>=1.16,<2.0` no `requirements.txt` + instrução de `pip freeze` no README; instalação em venv nova testada (EXIT 0, hub 1.33.0, `pip check` ok).
- `d90b19c` — PASSO 22: `clipador/avaliacao.py` — taxa de aprovação por vídeo e total.
- `9937d5f` — PASSO 23: `BONUS_RISADA = 1.0`; RISADA entre `inicio` do candidato e `fim + 3` soma bônus no filtro e na ordenação (campo `nota` salvo continua o da IA); GRITO sozinho não dá bônus; `executar` lê `eventos.json` se existir; pytest 12/12.

## Evidências do Passo 23 (último)
- `python -m pytest` → **12 passed** (6 antigos + 6 novos de bônus: passa filtro, GRITO não conta, fora da janela não conta, antes do início não conta, sem eventos não muda, ordenação pela nota efetiva).
- `main.py "videos" --refazer selecionar` rodou nos 3 vídeos: jfGta1 (12 cortes) e teste (3 cortes) refeitos com herança de status; `sem_audio` falhou em `selecionar` por não ter `transcricao.json` (vídeo sem áudio — limitação pré-existente, erro exibido conforme Passo 17).
- `python -m clipador.avaliacao` após o refazer:
  - jfGta1: aprovados=5 descartados=7 pendentes=0 taxa=42%
  - teste: aprovados=1 descartados=1 pendentes=1 taxa=50%
  - **TOTAL: taxa=43% — igual à base do Passo 22 (sem regressão).**

## Observações
- `saida\_teste21` (venv de teste do Passo 21) foi apagada.
- `MELHORIAS_CLIPADOR_QWEN.md` e este arquivo permanecem **não commitados** de propósito.
- A seção "Ideias para depois" do MELHORIAS **não foi implementada**, conforme pedido.