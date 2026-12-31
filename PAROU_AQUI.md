# PAROU AQUI — ponto de parada (31/12/2026)

## Estado geral
- **Passos 76–86: CONCLUÍDOS** — spec V2 inteira feita; tudo commitado e no
  GitHub (`origin/master`).
- Testes: **322 passed** (`$env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -m pytest -q`).
  A suíte tinha 361; o Passo 86 removeu 39 testes (`tests/test_app.py`,
  `tests/test_revisar.py` e 1 teste de `test_avaliacao.py` que cobria
  `_corte_manual` de `revisar.py`).
- `node --check` OK nos 3 JS (`editor.js`, `comum.js`, `processamento.js`).

## O que o Passo 86 fez (limpeza)
- Apagados `clipador/app.py` e `clipador/revisar.py` (telas antigas em Gradio).
- Apagados `tests/test_app.py` e `tests/test_revisar.py`.
- `tests/test_avaliacao.py` adaptado: `MOTIVOS_DESCARTE` agora vem de
  `clipador/regras.py`; saiu o `importorskip("gradio")`; o teste de
  `_corte_manual` saiu (corte manual da interface nova é coberto por
  `tests/test_servidor.py::test_post_corte_manual`).
- `requirements.txt`: `gradio` removido (`pywebview` continua — agora
  instalado no `.venv`, versão 6.2.1).
- CI (`.github/workflows/testes.yml`): `gradio` removido da instalação.
- `README.md`: reescrito para a interface nova — janela nativa (pywebview),
  tela de processamento, editor (atalhos A/D/espaço/Ctrl+Z, timeline com
  miniaturas), exportação em `prontos/` com `compilado.mp4` vertical, e a
  estrutura de arquivos atual (`janela.py`, `servidor.py`, `regras.py`,
  `web/`).
- Comentários históricos em `servidor.py`/`regras.py` que citam `revisar.py`
  foram mantidos (registram a origem das regras compartilhadas).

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
  interface nova, `GET /api/videos` lista os vídeos registrados.
- **Como iniciar**: duplo clique no `Clipador.bat` (já usa o `.venv` e, se não
  existir, cria e instala) ou `.venv\Scripts\python.exe -m clipador.janela`.
  Não usar o `python` do sistema.

## Próximo passo
- Nada pendente da spec. O usuário testa a build; correções viram novos
  pedidos.
- O Passo 86 foi executado após o aval do usuário ("tá bom, pode continuar até
  concluir o objetivo" — 31/12/2026).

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