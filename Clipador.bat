@echo off
rem Passo 38: abre o Clipador sem terminal.
rem Passo 75: agora abre a janela própria (clipador.janela); sem pywebview,
rem cai no navegador.
rem Usa o .venv do projeto se existir; senao cria e instala as dependencias.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m clipador.janela
) else (
    echo Criando ambiente virtual .venv...
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    ".venv\Scripts\python.exe" -m clipador.janela
)
rem Passo 55: só pausa se o app terminou com erro (fechar a janela senão).
if errorlevel 1 pause