"""Passo 9: a IA gera título, descrição e tags de cada corte não descartado.
Passo 54: `gerar_para_corte` separa a geração (a tela de revisão usa também);
`salvar_txt` grava `clipes/corte_XXX.txt` com título, descrição e `#tags`;
`executar` não sobrescreve mais corte com texto editado pelo usuário
(`textos_editados`).
Passo 60: `executar` apaga os `clipes/corte_*.txt` no começo e grava o .txt
no fim para todo corte não descartado que tenha título (inclusive editados)."""

from pathlib import Path

import ollama
from pydantic import BaseModel

import config
from clipador.util import cli, ler_json, salvar_json

PROMPT = """Você escreve título, descrição e tags de um clipe de vídeo engraçado.
Baseie-se SOMENTE nas falas abaixo. Não invente fatos que não estão nelas.
Título: em português do Brasil, chamativo, até 60 caracteres.
Descrição: em português do Brasil, até 2 frases.
Tags: de 5 a 8 tags curtas em português, sem hashtag."""


class Resposta(BaseModel):
    titulo: str
    descricao: str
    tags: list[str]


def gerar_para_corte(corte: dict, transcricao: dict) -> Resposta:
    """Passo 54: gera título, descrição e tags de um corte a partir das falas
    do trecho. Levanta `ValueError` quando o corte não tem falas e
    `RuntimeError` quando as três tentativas falham (inclusive com o Ollama
    fechado) — quem chama decide como avisar."""
    falas = [
        f"[{seg['inicio']:.1f}-{seg['fim']:.1f}] {seg['texto'].strip()}"
        for seg in transcricao["segmentos"]
        if seg["inicio"] >= corte["inicio"] and seg["fim"] <= corte["fim"] + 0.01
    ]
    if not falas:
        raise ValueError("o corte não tem falas.")
    bloco = "\n".join(falas)

    ultimo = None
    for tentativa in range(3):
        try:
            r = ollama.chat(
                model=config.MODELO_IA,
                messages=[
                    {"role": "system", "content": PROMPT},
                    {"role": "user", "content": bloco},
                ],
                format=Resposta.model_json_schema(),
                think=False,
                options={"temperature": 0.2, "num_ctx": 8192},
            )
            return Resposta.model_validate_json(r.message.content)
        except Exception as erro:
            ultimo = erro
            print(f"Corte {corte['id']}: tentativa {tentativa + 1} falhou: {erro}")

    raise RuntimeError(f"todas as tentativas falharam "
                       f"(o Ollama está aberto?): {ultimo}")


def salvar_txt(corte: dict, pasta: Path) -> Path:
    """Passo 54: grava `clipes/corte_XXX.txt` com título, descrição e `#tags`
    prontos para colar na plataforma de publicação. Aceita `tags` como lista
    ou como texto separado por vírgulas."""
    clipes = pasta / "clipes"
    clipes.mkdir(parents=True, exist_ok=True)
    tags = corte.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    linha_tags = " ".join(f"#{t.strip().lstrip('#')}" for t in tags if t.strip())
    partes = [(corte.get("titulo") or "").strip(),
              (corte.get("descricao") or "").strip()]
    if linha_tags:
        partes.append(linha_tags)
    caminho = clipes / f"corte_{corte['id']:03d}.txt"
    caminho.write_text("\n\n".join(partes) + "\n", encoding="utf-8")
    return caminho


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")
    transcricao = ler_json(pasta / "transcricao.json")

    # Passo 60: apaga os corte_XXX.txt antigos — ao refazer os id mudam e um
    # txt pode ficar com a descrição de outro clipe.
    for antigo in (pasta / "clipes").glob("corte_*.txt"):
        antigo.unlink()

    for corte in cortes:
        if corte["status"] == "descartado":
            continue
        # Passo 54: texto que o usuário já editou na revisão não é tocado.
        if corte.get("textos_editados"):
            print(f"Corte {corte['id']}: texto já editado, pulando.")
            continue
        try:
            resposta = gerar_para_corte(corte, transcricao)
        except ValueError:
            print(f"Corte {corte['id']}: sem falas, pulando.")
            continue
        except RuntimeError as erro:
            print(f"AVISO: corte {corte['id']} ficou sem textos: {erro}")
            continue

        corte["titulo"] = resposta.titulo
        corte["descricao"] = resposta.descricao
        corte["tags"] = resposta.tags
        print(f"Corte {corte['id']}: {corte['titulo']}")

    salvar_json(pasta / "cortes.json", cortes)

    # Passo 60: grava o .txt de todo corte não descartado que tenha título
    # (inclusive os que o usuário editou) — cada corte com o seu próprio txt.
    for corte in cortes:
        if corte["status"] != "descartado" and (corte.get("titulo") or "").strip():
            salvar_txt(corte, pasta)

    # Libera a placa.
    ollama.generate(model=config.MODELO_IA, keep_alive=0)


if __name__ == "__main__":
    cli(executar)