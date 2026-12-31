# PAROU AQUI — ponto de parada (31/12/2026)

## Estado geral
- **Passos 76–84: CONCLUÍDOS**, todos commitados e no GitHub (`origin/master`).
- HEAD: `e70f3e1` — "Passo84: Concluir exporta aprovados com compilado vertical em prontos/ ..."
- Testes: **356 passed** (`$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -m pytest -q`).
- `node --check` OK nos 3 JS (`editor.js`, `comum.js`, `processamento.js`).
- Árvore de trabalho limpa (só este arquivo de nota por fora).
- Passo 86 (apagar `app.py`/`revisar.py`/Gradio) continua **BLOQUEADO** até o usuário aprovar a nova tela.

## O que o Passo 84 fez (commit e70f3e1)
- `compilar.py`: nova função `juntar_verticais(prontos)` — pega `corte_*.mp4`
  (sufixo numérico; ignora `.tmp.mp4` sobrado), unifica cada um em
  `prontos/unificados/parte_NNN.mkv` (`-c:v copy -c:a pcm_s16le -ar 48000 -ac 2`)
  e junta em `prontos/compilado.mp4` (`-f concat -safe 0 -c:v copy -c:a aac -b:a 192k`).
  Padrão Passo 27 (.tmp → tamanho > 0 → replace). Vazio → `ValueError`.
- `servidor.py`: `_executar_exportacao` chama `compilar.juntar_verticais`
  (guard: só se existir `corte_*.mp4`); erro vira `"Compilado: {erro}"` em
  `estado["erros"]` sem parar os clipes.
- Frontend (`editor.js` + `index.html` + `estilo.css`): botão "Concluir"
  (`concluirExportacao`) — confirma "N clipes sem decisão não serão
  exportados. Continuar?" via `window.confirm`; POST `/exportar`; sondagem
  ~1 s mostrando "N de M" + erros por clipe em `#exportar-status`;
  `#btn-abrir-pasta` revelado no fim (POST `/abrir-pasta`);
  `restaurarExportacao()` retoma o status ao abrir o editor.
- Testes: `tests/test_passo84_concluir.py` (5 unitários de
  `juntar_verticais` com `subprocess.run` falso + 3 de fiação no servidor);
  fixture `exportacoes` e o teste de erro por clipe em `test_servidor.py`
  agora patcheiam `compilar.juntar_verticais`; checagem estática nova em
  `test_tela_editor.py`.

## Próximo passo: 85 — semântica do "Fechar"
Spec (arquivo de tarefas, L109–110):
- "Fechar" **no editor** → volta para a tela de processamento (não encerra).
- "Fechar" **na tela de processamento** → sai do programa de vez.
- Sair tem que encerrar: o servidor, o `main.py` (pipeline) e qualquer
  `ffmpeg` órfão.
- Alvos prováveis: `clipador/web/comum.js` (hoje os dois botões chamam
  `pedirParaEncerrar()` → POST `/api/encerrar`), rota `/api/encerrar` e
  `_PROCESSOS`/threads em `clipador/servidor.py`, e `clipador/janela.py`
  (como o pywebview fecha/avisa). Verificar o que `/api/encerrar` já faz
  (Passo 75) antes de mexer.
- Depois: pytest verde → commit `Passo85: ...` (sem acento) → push.

## Lembretes importantes
- UMA etapa por vez, em ordem; ler os arquivos antes de editar; mudar só o
  que a etapa pede; pytest verde por etapa; `git add -A` + commit + push.
- Não parar para perguntar nada (o usuário testa a build e volta com correções).
- Nunca dar `Popen` falso sem também patchear `util.tem_nvenc` → `lambda: False`.
- `_EXPORTACOES`/`_PROCESSOS`/`_PROXIES` sobrevivem entre TestClients →
  monkeypatch para dicts novos.
- Texto entra na página só via `textContent`/`value` (nunca `innerHTML`);
  classe com `display:flex` precisa de trava `[hidden] { display:none; }`.
- Não apagar `saida/`; imagens de referência (`docs/tela_processamento.png`,
  `docs/tela_editor.png`) NÃO existem — seguir sem elas.
- PowerShell: nada de substituir texto em fonte via shell; scripts temporários
  em `C:\Users\danie\AppData\Local\Temp\opencode`; avisos LF→CRLF no commit
  são inofensivos; conferir push com `git status -sb`.