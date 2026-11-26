#!/usr/bin/env python3
"""Baixa o MSWC em portugues, conta as palavras e monta dataset/<palavra>/.

Documentacao: docs/coletar_dados.md
"""

import argparse
import csv
import io
import os
import random
import sys
import tarfile
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

# Cada palavra candidata ganha a propria pasta em dataset/
CANDIDATAS = {
    "ativacao": ["controle", "televisão", "atenção", "sistema"],
    "energia": ["ligar", "desligar", "liga", "desliga"],
    "volume +": ["aumentar", "subir", "aumenta", "mais"],
    "volume -": ["diminuir", "abaixar", "diminui", "abaixa", "menos"],
    "canal +": ["próximo", "seguinte", "avançar", "cima"],
    "canal -": ["anterior", "voltar", "baixo"],
    "mudo": ["silêncio", "mudo", "parar"],
    "entrada": ["mudar", "entrada", "trocar"],
    "confirmar": ["confirmar"],
}

# Parecidas com os comandos: vao sempre para a classe "desconhecido"
PARECIDAS = ["para", "mas", "mês", "lugar", "baixa", "muda", "volta", "ligado",
             "controlar", "volume", "canal"]
MAX_POR_PARECIDA = 40
MAX_POR_PALAVRA_ALEATORIA = 2

IDIOMA = "pt"
BASE = "https://huggingface.co/datasets/MLCommons/ml_spoken_words/resolve/main/data"
URL_SPLITS = f"{BASE}/splits/{IDIOMA}/splits.tar.gz"
URL_N = f"{BASE}/wav/{IDIOMA}/{{split}}/n_files.txt"
URL_AUDIO = f"{BASE}/wav/{IDIOMA}/{{split}}/audio/{{n}}.tar.gz"
SPLITS = ["train", "dev", "test"]

PASTA_CACHE = Path("mswc_download")
PASTA_SAIDA = Path("dataset")


def normalizar(texto):
    return unicodedata.normalize("NFC", str(texto)).strip().lower()


def baixar(url, destino):
    """Baixa url para destino; se o arquivo ja existe, nao baixa de novo."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists() and destino.stat().st_size > 0:
        return destino
    parcial = destino.with_name(destino.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "coletar-dados-tcc/1.0"})
    try:
        with urllib.request.urlopen(req) as resp, open(parcial, "wb") as f:
            total = int(resp.headers.get("Content-Length") or 0)
            lido = 0
            while True:
                bloco = resp.read(1 << 20)
                if not bloco:
                    break
                f.write(bloco)
                lido += len(bloco)
                if total:
                    print(f"\r  {destino.name}: {lido / 1e6:7.1f} / {total / 1e6:.1f} MB",
                          end="", file=sys.stderr)
                else:
                    print(f"\r  {destino.name}: {lido / 1e6:7.1f} MB", end="", file=sys.stderr)
        print(file=sys.stderr)
    except Exception as erro:
        if parcial.exists():
            parcial.unlink()
        sys.exit(f"\nFalha ao baixar {url}\n  {erro}")
    parcial.rename(destino)
    return destino


def campo(linha, pos, coluna):
    i = pos.get(coluna)
    return linha[i].strip() if i is not None and i < len(linha) else ""


def ler_divisoes():
    """Le os CSVs de divisao e devolve uma lista de registros, um por audio."""
    arq = baixar(URL_SPLITS, PASTA_CACHE / "splits.tar.gz")
    registros = {}
    with tarfile.open(arq, "r:gz") as tar:
        for membro in tar:
            if not membro.isfile() or not membro.name.lower().endswith(".csv"):
                continue
            nome = Path(membro.name).stem.lower()
            split_do_nome = next((s for s in SPLITS if nome.endswith(s)), "")
            texto = io.TextIOWrapper(tar.extractfile(membro), encoding="utf-8", newline="")
            leitor = csv.reader(texto)
            cab = [c.strip().upper() for c in next(leitor, [])]
            if "WORD" not in cab or "LINK" not in cab:
                # cabecalho diferente do esperado: assume a ordem padrao do MSWC
                if len(cab) == 5:
                    cab = ["LINK", "WORD", "VALID", "SPEAKER", "GENDER"]
                elif len(cab) == 6:
                    cab = ["SET", "LINK", "WORD", "VALID", "SPEAKER", "GENDER"]
                else:
                    continue
            pos = {c: i for i, c in enumerate(cab)}
            for linha in leitor:
                if not linha:
                    continue
                link = campo(linha, pos, "LINK")
                audio_id = os.path.splitext("_".join(link.split("/")))[0]
                split = (campo(linha, pos, "SET") or split_do_nome).lower()
                if split not in SPLITS:
                    continue
                valido = (campo(linha, pos, "VALID") or campo(linha, pos, "IS_VALID")).lower()
                registros[audio_id] = {
                    "id": audio_id,
                    "arquivo": os.path.splitext(link.split("/")[-1])[0],
                    "palavra": normalizar(campo(linha, pos, "WORD")),
                    "split": split,
                    "valido": valido not in ("false", "0", "no"),
                    "locutor": campo(linha, pos, "SPEAKER"),
                    "genero": campo(linha, pos, "GENDER").upper(),
                }
    if not registros:
        sys.exit("Nao consegui ler nenhum registro dos CSVs de divisao.")
    return list(registros.values())


def resumir(registros, piso):
    """Gera as duas tabelas de contagem e imprime a das candidatas."""
    por_palavra = defaultdict(list)
    for r in registros:
        por_palavra[r["palavra"]].append(r)

    cab = ["funcao", "palavra", "total", "validos", "treino", "dev", "teste",
           "locutores", "masc", "fem", "situacao"]
    linhas = []
    grupos = dict(CANDIDATAS)
    grupos["parecidas"] = PARECIDAS
    for funcao, palavras in grupos.items():
        for p in palavras:
            p = normalizar(p)
            rs = por_palavra.get(p, [])
            validos = [r for r in rs if r["valido"]]
            sp = Counter(r["split"] for r in validos)
            gen = Counter(r["genero"] for r in validos)
            n = len(validos)
            situacao = "AUSENTE" if n == 0 else ("pouca" if n < piso else "ok")
            linhas.append([funcao, p, len(rs), n, sp["train"], sp["dev"], sp["test"],
                           len({r["locutor"] for r in validos if r["locutor"]}),
                           gen["MALE"], gen["FEMALE"], situacao])

    larg = [max(len(str(x)) for x in col) for col in zip(cab, *linhas)]

    def formatar(linha):
        return "  ".join(str(x).ljust(w) for x, w in zip(linha, larg))

    print()
    print(formatar(cab))
    print("  ".join("-" * w for w in larg))
    anterior = None
    for linha in linhas:
        if anterior is not None and linha[0] != anterior:
            print()
        anterior = linha[0]
        print(formatar(linha))
    print()

    with open("contagem_candidatas.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cab)
        w.writerows(linhas)

    with open("contagem_todas_palavras.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["palavra", "total", "validos", "locutores"])
        for p, rs in sorted(por_palavra.items(), key=lambda kv: -len(kv[1])):
            validos = [r for r in rs if r["valido"]]
            w.writerow([p, len(rs), len(validos),
                        len({r["locutor"] for r in validos if r["locutor"]})])

    print(f"Base: {len(registros)} audios, {len(por_palavra)} palavras diferentes.")
    print("Gerados: contagem_candidatas.csv, contagem_todas_palavras.csv")
    return por_palavra


def escolher(por_palavra, maximo, n_desconhecido, rng):
    """Decide quais audios extrair e para qual label. Devolve {audio_id: (label, registro)}."""
    escolhidos = {}
    candidatas = {normalizar(p) for ps in CANDIDATAS.values() for p in ps}

    for p in sorted(candidatas):
        validos = [r for r in por_palavra.get(p, []) if r["valido"]]
        if len(validos) > maximo:
            validos = rng.sample(validos, maximo)
        for r in validos:
            escolhidos[r["id"]] = (p, r)

    parecidas = {normalizar(p) for p in PARECIDAS} - candidatas
    for p in sorted(parecidas):
        validos = [r for r in por_palavra.get(p, []) if r["valido"]]
        if len(validos) > MAX_POR_PARECIDA:
            validos = rng.sample(validos, MAX_POR_PARECIDA)
        for r in validos:
            escolhidos[r["id"]] = ("desconhecido", r)

    outras = sorted(set(por_palavra) - candidatas - parecidas)
    rng.shuffle(outras)
    faltam = n_desconhecido
    for p in outras:
        if faltam <= 0:
            break
        validos = [r for r in por_palavra[p] if r["valido"]]
        if not validos:
            continue
        pegar = rng.sample(validos, min(MAX_POR_PALAVRA_ALEATORIA, len(validos), faltam))
        for r in pegar:
            escolhidos[r["id"]] = ("desconhecido", r)
        faltam -= len(pegar)

    return escolhidos


def extrair(escolhidos):
    """Baixa os pacotes de audio e grava so os audios escolhidos."""
    gravados = Counter()
    pendentes = Counter(r["split"] for _, r in escolhidos.values())

    for split in SPLITS:
        if pendentes[split] == 0:
            continue
        arq_n = baixar(URL_N.format(split=split), PASTA_CACHE / f"{split}_n_files.txt")
        n_pacotes = int(arq_n.read_text().strip())
        print(f"\n[{split}] {n_pacotes} pacote(s), {pendentes[split]} audios a extrair",
              file=sys.stderr)

        for n in range(n_pacotes):
            if pendentes[split] <= 0:
                break
            pacote = baixar(URL_AUDIO.format(split=split, n=n),
                            PASTA_CACHE / f"{split}_{n}.tar.gz")
            with tarfile.open(pacote, "r:gz") as tar:
                for membro in tar:
                    if not membro.isfile():
                        continue
                    audio_id = os.path.splitext(os.path.basename(membro.name))[0]
                    alvo = escolhidos.get(audio_id)
                    if alvo is None:
                        continue
                    label, r = alvo
                    pasta = PASTA_SAIDA / label
                    pasta.mkdir(parents=True, exist_ok=True)
                    if label == "desconhecido":
                        nome = f"desconhecido.{r['palavra']}_{r['arquivo']}.wav"
                    else:
                        nome = f"{label}.{r['arquivo']}.wav"
                    destino = pasta / nome
                    if not destino.exists():
                        destino.write_bytes(tar.extractfile(membro).read())
                    gravados[label] += 1
                    pendentes[split] -= 1
    return gravados


def main():
    ap = argparse.ArgumentParser(description="Baixa o MSWC pt e monta o dataset por label.")
    ap.add_argument("--so-contar", action="store_true",
                    help="So gera as contagens, sem baixar os audios")
    ap.add_argument("--max", type=int, default=1000, help="Maximo de audios por palavra")
    ap.add_argument("--desconhecido", type=int, default=600,
                    help="Audios aleatorios para a classe desconhecido")
    ap.add_argument("--piso", type=int, default=150,
                    help="Minimo de audios para a palavra ser considerada suficiente")
    ap.add_argument("--semente", type=int, default=42)
    args = ap.parse_args()

    print("Baixando a tabela de divisoes do MSWC ...", file=sys.stderr)
    registros = ler_divisoes()
    por_palavra = resumir(registros, args.piso)

    if args.so_contar:
        return

    rng = random.Random(args.semente)
    escolhidos = escolher(por_palavra, args.max, args.desconhecido, rng)
    print(f"\nVou extrair {len(escolhidos)} audios. O download dos pacotes e grande "
          "(alguns GB); fica em cache em mswc_download/.", file=sys.stderr)

    gravados = extrair(escolhidos)

    print("\nAudios gravados por label:")
    for label, n in sorted(gravados.items(), key=lambda kv: -kv[1]):
        print(f"  {label:<14} {n}")
    faltou = len(escolhidos) - sum(gravados.values())
    if faltou:
        print(f"\nAtencao: {faltou} audios escolhidos nao foram encontrados nos pacotes.")
    print(f"\nPronto. Dataset em: {PASTA_SAIDA.resolve()}")


if __name__ == "__main__":
    main()
