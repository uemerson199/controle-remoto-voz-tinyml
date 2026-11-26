#!/usr/bin/env python3
"""Baixa ruido real (classe noise do conjunto de palavras-chave do Edge Impulse)
e monta dataset_final/_noise_/.

Documentacao: docs/baixar_ruido.md
"""

import argparse
import io
import json
import random
import sys
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf

URL = "https://cdn.edgeimpulse.com/datasets/Audio+Classification+-+Keyword+Spotting.zip"
ROTULO_NA_BASE = "noise"
TAXA = 16000
PASTA_CACHE = Path("ruido_download")
LABEL = "_noise_"   # o firmware trata classes que comecam com "_" como ruido
PASTA_SAIDA = Path("dataset_final") / LABEL


def baixar(url, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists() and destino.stat().st_size > 0:
        return destino
    parcial = destino.with_name(destino.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "baixar-ruido-tcc/1.0"})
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
                fim = f" / {total / 1e6:.1f} MB" if total else " MB"
                print(f"\r  baixando: {lido / 1e6:6.1f}{fim}", end="", file=sys.stderr)
        print(file=sys.stderr)
    except Exception as erro:
        if parcial.exists():
            parcial.unlink()
        sys.exit(f"\nFalha ao baixar {url}\n  {erro}")
    parcial.rename(destino)
    return destino


def arquivos_de_ruido(z):
    """Acha os audios de ruido pelo info.labels do pacote e pelo nome do arquivo."""
    achados = set()
    for nome in z.namelist():
        if not nome.endswith("info.labels"):
            continue
        pasta = nome[: -len("info.labels")]
        try:
            for item in json.loads(z.read(nome)).get("files", []):
                rotulo = item.get("label", {})
                rotulo = rotulo.get("label", "") if isinstance(rotulo, dict) else str(rotulo)
                if rotulo.lower() == ROTULO_NA_BASE:
                    achados.add(pasta + item.get("path", ""))
        except (ValueError, KeyError):
            pass
    todos = set(z.namelist())
    achados &= todos
    for nome in todos:
        base = nome.rsplit("/", 1)[-1].lower()
        pasta_pai = nome.rsplit("/", 2)[-2].lower() if nome.count("/") else ""
        if base.endswith(".wav") and (base.startswith(ROTULO_NA_BASE) or pasta_pai == ROTULO_NA_BASE):
            achados.add(nome)
    return sorted(achados)


def ler_riff(dados):
    """Leitor de WAV proprio, para arquivos que o soundfile recusa."""
    if dados[:4] != b"RIFF" or dados[8:12] != b"WAVE":
        raise ValueError(f"nao e WAV (comeca com {dados[:12]!r})")
    pos, fmt, corpo = 12, None, None
    while pos + 8 <= len(dados):
        ident = dados[pos:pos + 4]
        tam = int.from_bytes(dados[pos + 4:pos + 8], "little")
        bloco = dados[pos + 8:pos + 8 + tam] if tam < len(dados) else dados[pos + 8:]
        if ident == b"fmt ":
            fmt = bloco
        elif ident == b"data":
            corpo = bloco
            break
        pos += 8 + tam + (tam & 1)
    if fmt is None or corpo is None:
        raise ValueError("WAV sem bloco fmt ou data")
    codigo = int.from_bytes(fmt[0:2], "little")
    canais = int.from_bytes(fmt[2:4], "little")
    sr = int.from_bytes(fmt[4:8], "little")
    bits = int.from_bytes(fmt[14:16], "little")
    if codigo == 65534 and len(fmt) >= 26:          # WAVE_FORMAT_EXTENSIBLE
        codigo = int.from_bytes(fmt[24:26], "little")
    passo = bits // 8
    corpo = corpo[: len(corpo) // (passo * canais) * passo * canais]
    if codigo == 3 and bits == 32:
        x = np.frombuffer(corpo, "<f4").astype(np.float32)
    elif codigo == 1 and bits == 16:
        x = np.frombuffer(corpo, "<i2").astype(np.float32) / 32768
    elif codigo == 1 and bits == 32:
        x = np.frombuffer(corpo, "<i4").astype(np.float32) / 2147483648
    elif codigo == 1 and bits == 24:
        b = np.frombuffer(corpo, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = (v - ((v & 0x800000) << 1)).astype(np.float32) / 8388608
    elif codigo == 1 and bits == 8:
        x = (np.frombuffer(corpo, np.uint8).astype(np.float32) - 128) / 128
    else:
        raise ValueError(f"formato WAV nao suportado (codigo {codigo}, {bits} bits)")
    return x.reshape(-1, max(1, canais)).mean(axis=1), sr


def ler_audio(dados):
    """Devolve (amostras mono, taxa): tenta soundfile, o leitor proprio e o JSON do Edge Impulse."""
    erros = []
    try:
        x, sr = sf.read(io.BytesIO(dados), dtype="float32", always_2d=True)
        return x.mean(axis=1), sr
    except Exception as erro:
        erros.append(f"soundfile: {erro}")
    try:
        return ler_riff(dados)
    except Exception as erro:
        erros.append(f"leitor proprio: {erro}")
    try:
        carga = json.loads(dados)["payload"]
        v = np.asarray(carga["values"], dtype=np.float32).reshape(len(carga["values"]), -1)[:, 0]
        return v / 32768, int(round(1000 / carga["interval_ms"]))
    except Exception as erro:
        erros.append(f"json: {type(erro).__name__}")
    raise ValueError("; ".join(erros))


def main():
    ap = argparse.ArgumentParser(description="Baixa ruido real e monta a classe _noise_.")
    ap.add_argument("--quantidade", type=int, default=300)
    ap.add_argument("--semente", type=int, default=42)
    args = ap.parse_args()

    pacote = baixar(URL, PASTA_CACHE / "keyword_spotting.zip")
    try:
        z = zipfile.ZipFile(pacote)
    except zipfile.BadZipFile:
        pacote.unlink()
        sys.exit("O arquivo baixado veio corrompido. Rode de novo.")

    nomes = arquivos_de_ruido(z)
    if not nomes:
        exemplos = "\n  ".join(z.namelist()[:15])
        sys.exit("Nao achei audios de ruido dentro do pacote. Os primeiros arquivos sao:\n  "
                 + exemplos)

    rng = random.Random(args.semente)
    rng.shuffle(nomes)
    PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
    for antigo in PASTA_SAIDA.glob(f"{LABEL}.*.wav"):
        antigo.unlink()

    n = 0
    falhas, curtos = [], 0
    for nome in nomes:
        if n >= args.quantidade:
            break
        try:
            x, sr = ler_audio(z.read(nome))
        except Exception as erro:
            falhas.append((nome, str(erro)))
            continue
        if sr != TAXA:
            x = np.interp(np.arange(0, len(x), sr / TAXA), np.arange(len(x)), x).astype(np.float32)
        if len(x) < TAXA // 2:
            curtos += 1
            continue
        # audio longo vira varios pedacos de 1 s; um pedaco final curto e completado
        for ini in range(0, len(x), TAXA):
            pedaco = x[ini:ini + TAXA]
            if len(pedaco) < TAXA // 2 or n >= args.quantidade:
                break
            if len(pedaco) < TAXA:
                pedaco = np.tile(pedaco, 2)[:TAXA]
            sf.write(PASTA_SAIDA / f"{LABEL}.{n:04d}.wav", pedaco, TAXA, subtype="PCM_16")
            n += 1

    print(f"{n} audios de ruido (de {len(nomes)} disponiveis na base).")
    if n == 0 or falhas:
        extensoes = sorted({nome.rsplit(".", 1)[-1] for nome in nomes})
        print(f"\nDiagnostico: {len(falhas)} arquivos nao puderam ser lidos, {curtos} eram "
              f"curtos demais. Extensoes encontradas: {extensoes}")
        for nome, erro in falhas[:3]:
            print(f"  {nome}\n    {erro}")
        if n == 0:
            sys.exit("Nenhum audio foi gravado.")
    print(f"Pasta pronta para o Edge Impulse: {PASTA_SAIDA.resolve()}")


if __name__ == "__main__":
    main()
