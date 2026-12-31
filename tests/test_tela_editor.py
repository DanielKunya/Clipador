"""Passo 81: tela do editor — checagens estáticas da interface nova.
A rota de trás já existia (Passos 66/72/77); o que mudou foi `web/editor.js`
e `web/estilo.css`. Os testes conferem a consistência entre o JS e o HTML:
todo id citado no JS com `getElementById` precisa existir no `index.html`,
e a regra do projeto (texto só via textContent/value, nunca innerHTML)
vale para todos os arquivos JS."""

import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

PASTA_WEB = RAIZ / "clipador" / "web"


def _ler(caminho: Path) -> str:
    return caminho.read_text(encoding="utf-8")


def test_editor_js_existe():
    assert (PASTA_WEB / "editor.js").is_file()


def test_js_nunca_usa_innerhtml():
    # Regra do projeto: texto da IA/usuário só entra via textContent/value.
    # Comentários que citam a regra ("limpa sem innerHTML") não contam.
    for arquivo in PASTA_WEB.glob("*.js"):
        codigo = _ler(arquivo)
        codigo = re.sub(r"/\*.*?\*/", "", codigo, flags=re.S)  # bloco
        codigo = re.sub(r"//[^\n]*", "", codigo)               # linha
        assert "innerHTML" not in codigo, arquivo.name


def test_ids_do_editor_existem_no_html():
    html = _ler(PASTA_WEB / "index.html")
    ids_no_html = set(re.findall(r'id="([^"]+)"', html))
    js = _ler(PASTA_WEB / "editor.js")
    ids_no_js = set(re.findall(r'getElementById\("([^"]+)"\)', js))
    faltando = ids_no_js - ids_no_html
    assert not faltando, f"ids sem elemento no HTML: {sorted(faltando)}"


def test_editor_cobre_os_elementos_do_passo_81():
    # Os controles que o passo 81 exige precisam estar no HTML.
    html = _ler(PASTA_WEB / "index.html")
    for id_esperado in ("lista-clipes", "video-editor", "campo-titulo",
                        "campo-descricao", "campo-tags", "area-falas",
                        "marca-engracado", "marca-interessante",
                        "btn-aprovar", "btn-desaprovar", "campo-motivo"):
        assert f'id="{id_esperado}"' in html


def test_editor_usa_as_rotas_existentes():
    js = _ler(PASTA_WEB / "editor.js")
    # Cortes (PATCH), transcrição (GET) e falas (PATCH) — rotas dos
    # Passos 66/72 que o editor consome.
    assert "/cortes/" in js
    assert "/transcricao" in js
    assert "/falas/" in js
    assert "/midia" in js


def test_editor_linha_do_tempo_usa_a_rota_quadro():
    # Passo 82: a linha do tempo busca os quadros de fundo em /quadro.
    js = _ler(PASTA_WEB / "editor.js")
    assert "/quadro?t=" in js
    # Limites de duração do Passo 82 (3 a 180 s) ficam no frontend.
    assert "LT_LIMITE_MIN = 3" in js
    assert "LT_LIMITE_MAX = 180" in js


def test_editor_prepara_o_video_com_aviso_na_tela():
    # Passo 83: a página consulta /proxy antes de carregar o <video> e
    # mostra "Preparando o vídeo… X%" no aviso sobre o vídeo; erro do
    # <video> também aparece na tela.
    html = _ler(PASTA_WEB / "index.html")
    assert 'id="aviso-video"' in html
    js = _ler(PASTA_WEB / "editor.js")
    assert '"/proxy"' in js
    assert "Preparando o vídeo" in js
    assert 'addEventListener("error"' in js
    assert "mostrarAvisoVideo" in js
    # O aviso é um flex: precisa da trava de [hidden] (regra do projeto).
    css = _ler(PASTA_WEB / "estilo.css")
    assert ".aviso-video[hidden]" in css


def test_editor_concluir_exporta_com_status_e_abrir_pasta():
    # Passo 84: "Concluir" dispara o exportar, mostra o progresso "N de M"
    # e os erros por clipe em #exportar-status, e revela "Abrir pasta" no
    # final.
    html = _ler(PASTA_WEB / "index.html")
    assert 'id="exportar-status"' in html
    assert 'id="btn-abrir-pasta"' in html
    js = _ler(PASTA_WEB / "editor.js")
    assert '"/exportar"' in js
    assert '"/abrir-pasta"' in js
    assert '"btn-concluir"' in js
    # Item 1: aviso dos clipes sem decisão, com o texto do passo.
    assert "clipes sem decisão não serão exportados. Continuar?" in js
    # Item 4: progresso no formato "N de M" (ex.: "3 de 12").
    assert '" de "' in js
    # O status é um container que pode ser escondido: trava de [hidden].
    css = _ler(PASTA_WEB / "estilo.css")
    assert ".exportar-status[hidden]" in css