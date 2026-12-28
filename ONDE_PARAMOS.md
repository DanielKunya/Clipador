# ONDE PARAMOS (marcador de parada)

**Data da parada:** 27/12/2026, após concluir o PASSO 39.
**Estado do git:** `master` em `353794a` (Passo 39 commitado). Working tree limpo —
apenas `EVOLUCAO_CLIPADOR_QWEN_v2.md`, `MELHORIAS_CLIPADOR_QWEN.md` e
`PROGRESSO_CLIPADOR.md` como untracked (de propósito, não commitar).
**Push pendente:** os commits dos Passos 34 a 39 estão LOCAIS (origin/master está em `9937d5f`, Passo 23). Perguntar ao usuário antes de dar push.

## Concluído
- Passos 15 a 39 de `EVOLUCAO_CLIPADOR_QWEN_v2.md` — todos implementados, verificados e commitados (um commit por passo).
- Últimos commits:
  - `f1ed314` Passo 37 (revisão rápida: atalhos A/D, contador, filtro, prévia 10s)
  - `0cd9244` Passo 38 (`Clipador.bat` + `clipador/app.py`, 86 testes)
  - `353794a` Passo 39 (`diagnostico.py` + fallback `libx264` em `clipador/cortar.py` via `tem_nvenc()` em `clipador/util.py`, 107 testes)
- Evidências do Passo 39: `python -m pytest -q` → **107 passed**; `python diagnostico.py` → 8/8 OK, exit 0; corte real de 2s com `libx264` forçado funcionou em pasta temporária (656 KB, `saida/` intocado).

## Próximos passos (RESTAM 2)
### PASSO 40: resumo e limpeza
- No fim do lote: escrever `saida/resumo.txt` com tempo por etapa, total de cortes e erros.
- Opção `--limpar` que apaga SÓ `audio.wav`, `quadros/` e `unificados/`.
- Pontos de toque: `main.py` (`processar_video`, `_rodar_etapa`, args de CLI). Cuidado: nunca apagar aprovações, clipes válidos nem `saida/` em geral — só os 3 itens acima.
- Depois: testes novos, rodar pytest, commitar.

### PASSO 41: testes automáticos no GitHub
- Criar `.github/workflows/testes.yml` rodando `python -m pytest` a cada push, instalando SÓ `pytest` e `numpy`.
- Os testes NÃO podem exigir GPU, Ollama ou FFmpeg. Já existe `pytest.importorskip("gradio")` em test_app.py/test_revisar.py e pysubs2 em test_legendas.py — verificar se mais algum teste precisa de importorskip (ex.: algo que importe `clipador.notas`/`reavaliar` que usam ollama, ou `clipador.util.duracao` que usa ffprobe).
- Rodar pytest localmente mais uma vez, commitar. **Aí TODAS as etapas estarão concluídas.**

## Regras que valem (seção 0 do spec)
- Fazer SÓ o passo atual; depois escrever `PASSO CONCLUÍDO` e parar.
- Código completo (sem "..."); não renomear funções/campos (pode adicionar).
- Nunca deletar aprovações, clipes válidos ou `saida/`.
- Não afirmar teste como passado sem mostrar resultado.
- Um commit por passo.
- A seção "Ideias para depois" (5 itens) NÃO deve ser implementada.

## Como rodar as coisas
- Testes: `$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -m pytest -q` (de D:\Clipador; o python do sistema não tem pytest).
- App sem terminal: `Clipador.bat` (ou `.venv\Scripts\python.exe -m clipador.app`).
- Diagnóstico: `.venv\Scripts\python.exe diagnostico.py`.
- PowerShell: evitar `\"` dentro de `python -c`; para scripts temporários, criar arquivo em D:\Clipador e apagar depois.