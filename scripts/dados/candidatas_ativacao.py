#!/usr/bin/env python3
"""Procura no MSWC palavras com mais gravacoes reais para servir de palavra de ativacao.

Documentacao: docs/candidatas_ativacao.md
"""

import argparse
import csv
import re
import sys
import unicodedata
from pathlib import Path

COM_SENTIDO = [
    "controle", "comando", "televisão", "atenção", "assistente", "aparelho", "sistema",
    "computador", "máquina", "operador", "ativar", "acionar", "escuta", "escute", "ouvir",
    "ouça", "olá", "ajuda", "socorro", "aurora", "brasil", "música", "janela", "cinema",
    "tela", "imagem", "pergunta", "resposta", "família", "amigo", "senhor", "senhora",
    "obrigado", "começar", "iniciar", "acordar", "acorda", "alô", "rádio", "canal",
    "programa", "novela", "notícia", "importante", "presente", "agora", "pronto",
]

# Palavras muito comuns na fala disparariam a ativacao a toda hora
FUNCIONAIS = set("""a o e é de da do das dos que para por com sem em no na nos nas um uma
uns umas se não sim mas mais ou como quando onde porque quem qual isso isto aquilo ele ela
eles elas eu tu você vocês nós ser estar ter haver fazer ir foi era são está estava muito
tem têm já também então depois antes ainda sobre entre até pela pelo pelas pelos este esta
esse essa aquele aquela todo toda todos todas outro outra outros outras mesmo mesma""".split())


def sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto)
                   if unicodedata.category(c) != "Mn").lower()


def silabas(palavra):
    """Aproximacao: cada grupo de vogais conta como uma silaba."""
    return max(1, len(re.findall(r"[aeiouyáàâãéêíóôõúü]+", palavra.lower())))


def main():
    ap = argparse.ArgumentParser(description="Lista candidatas a palavra de ativacao.")
    ap.add_argument("--csv", default="contagem_todas_palavras.csv")
    ap.add_argument("--min-locutores", type=int, default=30)
    ap.add_argument("--min-silabas", type=int, default=3)
    ap.add_argument("--top", type=int, default=60)
    args = ap.parse_args()
    if not Path(args.csv).exists():
        sys.exit(f"Nao achei {args.csv}. Rode antes: python coletar_dados.py --so-contar")

    tabela = {}
    with open(args.csv, encoding="utf-8") as f:
        for linha in csv.DictReader(f):
            tabela[linha["palavra"]] = (int(linha["validos"]), int(linha["locutores"]))
    por_chave = {}
    for palavra, valores in tabela.items():
        por_chave.setdefault(sem_acento(palavra), (palavra, valores))

    print("1) Palavras com sentido para ativacao")
    print(f"   {'palavra':<14} {'clipes':>7} {'locutores':>10} {'silabas':>8}")
    linhas = []
    for palavra in COM_SENTIDO:
        if palavra in tabela:
            achada = (palavra, tabela[palavra])
        else:
            achada = por_chave.get(sem_acento(palavra))
        if achada:
            nome, (validos, locutores) = achada
            linhas.append((locutores, nome, validos))
        else:
            linhas.append((0, palavra, 0))
    for locutores, nome, validos in sorted(linhas, reverse=True):
        print(f"   {nome:<14} {validos:>7} {locutores:>10} {silabas(nome):>8}")

    print(f"\n2) Mais locutores, {args.min_silabas}+ silabas, {args.min_locutores}+ locutores "
          f"(top {args.top})")
    print(f"   {'palavra':<16} {'clipes':>7} {'locutores':>10} {'silabas':>8}")
    candidatas = [(loc, p, val) for p, (val, loc) in tabela.items()
                  if loc >= args.min_locutores and silabas(p) >= args.min_silabas
                  and sem_acento(p) not in FUNCIONAIS and p.isalpha()]
    for locutores, palavra, validos in sorted(candidatas, reverse=True)[: args.top]:
        print(f"   {palavra:<16} {validos:>7} {locutores:>10} {silabas(palavra):>8}")


if __name__ == "__main__":
    main()
