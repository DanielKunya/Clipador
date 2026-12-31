# PAROU AQUI — ponto de parada (31/12/2026)

## Estado geral
- **Passos 76–85: CONCLUÍDOS**, todos commitados e no GitHub (`origin/master`).
- Testes: **361 passed** (`$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -m pytest -q`).
- `node --check` OK nos 3 JS (`editor.js`, `comum.js`, `processamento.js`).
- Passo 86 (apagar `app.py`/`revisar.py`/Gradio) continua **BLOQUEADO** até o
  usuário aprovar a nova tela. **Não apagar nada ainda.**

## O que o Passo 85 fez
- `web/comum.js`: "Fechar" **no editor** agora chama `fecharEditor()` —
  volta para a tela de processamento (`mostrarTela("tela-processamento")`)
  e engatilha `aoVoltarProcessamento()` se existir; **NÃO** encerra nada.
  "Fechar" **na tela de processamento** continua igual: confirmação quando
  `window.processamentoAtivo` e depois `pedirParaEncerrar()`
  (POST `/api/encerrar`).
- `web/processamento.js`: nova função `aoVoltarProcessamento()` —
  re-renderiza etapas/log do estado atual **sem** abrir o editor de novo
  (nada de `terminarComSucesso`/`abrirTelaEditor` aqui); se o processamento
  ainda roda, retoma `comecarSondagem()`; se falhou, mostra o aviso com os
  botões; se concluiu, só esconde o aviso.
- `servidor.py`: `encerrar_servidor()` agora mata também a própria árvore
  (`_matar_pid(os.getpid())`) antes do `os._exit(0)` — no Windows o
  `taskkill /T /F` leva os ffmpeg lançados direto pelo servidor (proxy,
  quadro, exportação) que antes ficariam órfãos.
- Testes: novo `tests/test_passo85_fechar.py` (2 de encerrar com árvore
  própria + 3 estáticos de JS); asserção de `test_janela.py`
  `test_encerrar_servidor_mata_vivos_e_sai` atualizada para
  `kills == [11, os.getpid()]`.

## Correção de ambiente (pós-Passo 85)
- Erro do usuário: `python -m clipador.janela` rodando com o **Python do
  sistema** (`D:\Python\python.exe`) → `ModuleNotFoundError: No module named
  'ollama'`. As dependências estão no `.venv`.
- `pywebview` não estava instalado no `.venv` (consta no `requirements.txt`):
  instalado **pywebview 6.2.1** — agora abre janela nativa (antes caía no
  navegador por falta do pacote).
- `clipador/janela.py`: guarda em `__main__` — se faltar dependência, imprime
  orientação clara ("use o Clipador.bat ou ative o .venv") e sai com código 1
  (o `if errorlevel 1 pause` do `Clipador.bat` mantém a janela aberta).
- Verificado sem GUI: servidor sobe em porta livre, `GET /` devolve 200 com a
  interface nova, `GET /api/videos` lista os vídeos registrados; pytest
  **361 passed**.
- **Como iniciar**: duplo clique no `Clipador.bat` (já usa o `.venv` e, se não
  existir, cria e instala) ou `.venv\Scripts\python.exe -m clipador.janela`.
  Não usar o `python` do sistema.

## Próximo passo: 86 — limpeza (SÓ COM APROVAÇÃO DO USUÁRIO)
Spec (L112–113): apagar `app.py`, `revisar.py`, Gradio do `requirements.txt`
e do CI, e atualizar o README. **Só depois que o usuário aprovar a tela
nova** — ele vai testar a build e voltar com correções/aprovação.
Ao aprovar: apagar os arquivos, remover `gradio` de `requirements.txt`,
ajustar o workflow do CI (`.github/workflows/`), reescrever o README para a
interface nova (pywebview + FastAPI, sem Gradio), apagar os testes que cobrem
`app.py`/`revisar.py` (`tests/test_app.py` e similares — conferir antes),
pytest verde → commit `Passo86: ...` → push.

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