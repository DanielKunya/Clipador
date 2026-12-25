"""Passo 9: a IA gera título, descrição e tags de cada corte não descartado."""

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


def executar(video: Path, pasta: Path) -> None:
    cortes = ler_json(pasta / "cortes.json")
    transcricao = ler_json(pasta / "transcricao.json")

    for corte in cortes:
        if corte["status"] == "descartado":
            continue
        falas = [
            f"[{seg['inicio']:.1f}-{seg['fim']:.1f}] {seg['texto'].strip()}"
            for seg in transcricao["segmentos"]
            if seg["inicio"] >= corte["inicio"] and seg["fim"] <= corte["fim"] + 0.01
        ]
        if not falas:
            print(f"Corte {corte['id']}: sem falas, pulando.")
            continue
        bloco = "\n".join(falas)

        resposta = None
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
                resposta = Resposta.model_validate_json(r.message.content)
                break
            except Exception as erro:
                print(f"Corte {corte['id']}: tentativa {tentativa + 1} falhou: {erro}")

        if resposta is None:
            print(f"AVISO: corte {corte['id']} ficou sem textos.")
            continue

        corte["titulo"] = resposta.titulo
        corte["descricao"] = resposta.descricao
        corte["tags"] = resposta.tags
        print(f"Corte {corte['id']}: {corte['titulo']}")

    salvar_json(pasta / "cortes.json", cortes)

    # Libera a placa.
    ollama.generate(model=config.MODELO_IA, keep_alive=0)


if __name__ == "__main__":
    cli(executar)