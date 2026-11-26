#!/usr/bin/env python3
"""Mistura o som gravado da TV nas palavras, em varias relacoes sinal-ruido.

Documentacao: docs/misturar_ruido.md
"""

import argparse
import random
import sys
import unicodedata
from pathlib import Path

import numpy as np
import soundfile as sf

TAXA = 16000
PASTA_SAIDA = Path("dataset_ruidoso")

LABELS = {
    "controle": "Controle", "ligar": "Ligar", "desligar": "Desligar",
    "aumentar": "Aumentar", "diminuir": "Diminuir", "proximo": "Proximo",
    "voltar": "Voltar", "mudar": "Mudar", "silencio": "Silencio",
    "confirmar": "Confirmar", "desconhecido": "Desconhecido",
}


def sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto)
                   if unicodedata.category(c) != "Mn").lower()


def ler(caminho):
    """Le um WAV e devolve exatamente 1 s, 16 kHz, mono."""
    x, sr = sf.read(caminho, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if sr != TAXA:
        x = np.interp(np.arange(0, len(x), sr / TAXA), np.arange(len(x)), x).astype(np.float32)
    return np.pad(x[:TAXA], (0, max(0, TAXA - len(x))))


def rms_da_fala(x):
    """RMS so dos quadros de 20 ms com fala (acima de 10% do quadro mais forte)."""
    q = x[: len(x) // 320 * 320].reshape(-1, 320)
    energia = np.sqrt((q ** 2).mean(axis=1))
    ativos = energia[energia > 0.1 * energia.max()] if energia.max() > 0 else energia
    return float(np.sqrt((ativos ** 2).mean())) if len(ativos) else 0.0


def achar_pastas(bases):
    """Junta os WAV de cada palavra, procurando pastas com o nome da classe em cada base."""
    fontes = {}
    for base in bases:
        if not base.is_dir():
            continue
        for pasta in base.iterdir():
            chave = sem_acento(pasta.name)
            if pasta.is_dir() and chave in LABELS:
                fontes.setdefault(chave, []).extend(sorted(pasta.glob("*.wav")))
    return fontes


def main():
    ap = argparse.ArgumentParser(description="Mistura o som da TV nas palavras.")
    ap.add_argument("--dados", type=Path, default=Path("dataset_final"),
                    help="pasta criada pelo gerar_sintetico.py")
    ap.add_argument("--gravacoes", type=Path, default=Path("gravacoes"),
                    help="pasta criada pelo gravar.py")
    ap.add_argument("--ruido", type=Path, default=None,
                    help="pasta com o som da TV (padrao: <gravacoes>/ruido_tv)")
    ap.add_argument("--por-classe", type=int, default=120)
    ap.add_argument("--snr", type=float, nargs="+", default=[0, 3, 6, 10, 15])
    ap.add_argument("--palavras", nargs="+", default=None, help="so estas classes")
    ap.add_argument("--so-gravacoes", action="store_true",
                    help="usa so as gravacoes feitas pela placa como fonte")
    ap.add_argument("--prefixo", default="mix")
    ap.add_argument("--semente", type=int, default=7)
    args = ap.parse_args()

    pasta_ruido = args.ruido or args.gravacoes / "ruido_tv"
    ruidos = sorted(pasta_ruido.glob("*.wav")) if pasta_ruido.is_dir() else []
    if len(ruidos) < 20:
        sys.exit(f"Achei so {len(ruidos)} audios de TV em {pasta_ruido}.")
    bases = [args.gravacoes] if args.so_gravacoes else [args.dados, args.gravacoes]
    fontes = achar_pastas(bases)
    if not fontes:
        sys.exit("Nao achei as pastas das palavras.")

    rng = random.Random(args.semente)
    gen = np.random.default_rng(args.semente)
    print(f"Ruido de TV: {len(ruidos)} audios. Relacoes sinal-ruido: {args.snr} dB\n")
    print(f"  {'classe':<14} {'fontes':>7} {'gerados':>8}")
    escolhidas = {sem_acento(p) for p in args.palavras} if args.palavras else None
    for chave, label in LABELS.items():
        if escolhidas and chave not in escolhidas:
            continue
        arquivos = fontes.get(chave, [])
        saida = PASTA_SAIDA / label
        if saida.exists():
            for antigo in saida.glob(f"*.{args.prefixo}_*.wav"):
                antigo.unlink()
        if not arquivos:
            print(f"  {label:<14} {0:>7} {'-':>8}   (pasta nao encontrada)")
            continue
        saida.mkdir(parents=True, exist_ok=True)
        escolhidos = rng.sample(arquivos, min(len(arquivos), args.por_classe))
        while len(escolhidos) < args.por_classe:
            escolhidos.append(rng.choice(arquivos))
        feitos = 0
        for arq in escolhidos:
            try:
                voz = ler(arq)
                ruido = ler(rng.choice(ruidos))
            except Exception as erro:
                print(f"    pulei {arq.name}: {erro}")
                continue
            rv, rr = rms_da_fala(voz), float(np.sqrt((ruido ** 2).mean()))
            if rv == 0 or rr == 0:
                continue
            snr = rng.choice(args.snr) + rng.uniform(-1.5, 1.5)
            ruido = np.roll(ruido, rng.randint(0, TAXA - 1)) * (rv / rr) / (10 ** (snr / 20))
            mix = voz + ruido
            mix = mix / max(1e-6, np.abs(mix).max()) * rng.uniform(0.3, 0.9)
            mix += gen.normal(0, 1e-4, TAXA).astype(np.float32)
            sf.write(saida / f"{label}.{args.prefixo}_{feitos:04d}.wav",
                     mix.astype(np.float32), TAXA, subtype="PCM_16")
            feitos += 1
        print(f"  {label:<14} {len(arquivos):>7} {feitos:>8}")
    print(f"\nArquivos em {PASTA_SAIDA.resolve()}")


if __name__ == "__main__":
    main()
