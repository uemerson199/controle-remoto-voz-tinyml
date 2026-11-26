#!/usr/bin/env python3
"""Completa cada palavra com voz sintetica (edge-tts) e monta dataset_final/<Label>/.

Documentacao: docs/gerar_sintetico.md
"""

import argparse
import asyncio
import io
import random
import shutil
import sys
import unicodedata
from fractions import Fraction
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

VOCABULARIO = ["controle", "ligar", "desligar", "aumentar", "diminuir",
               "próximo", "voltar", "mudar", "silêncio", "confirmar"]

# Palavras que nao sao comandos, em voz sintetica, para a classe Desconhecido.
# Sem elas o modelo aprenderia "voz sintetica = comando".
DISTRATORES = [
    "ligado", "ligação", "desligado", "mudança", "mudo", "muda", "próxima",
    "voltou", "volta", "confirmado", "aumento", "controlar", "silencioso",
    "para", "mas", "mês", "lugar", "baixa", "volume", "canal", "televisão",
    "casa", "hoje", "agora", "obrigado", "filme", "jogo", "música", "comida",
    "água", "porta", "janela", "quero", "pode", "falar", "amanhã", "depois",
    "tudo", "nada", "noite", "cozinha", "telefone", "celular", "médico",
    "remédio", "família", "trabalho", "bom dia", "boa noite",
]

VOZES_PADRAO = ["pt-BR-FranciscaNeural", "pt-BR-AntonioNeural",
                "pt-BR-ThalitaMultilingualNeural"]
VELOCIDADES = [-15, -10, -5, 0, 5, 10, 15, 20]   # %
TONS = [-15, -10, -5, 0, 5, 10, 15]              # Hz
FINAIS = [".", "!"]
MAX_FALAS_POR_PALAVRA = 80   # pedidos ao servico por palavra; o resto e variacao local

TAXA = 16000
PASTA_CACHE = Path("tts_cache")
PASTA_SAIDA = Path("dataset_final")


def label_de(palavra):
    """'próximo' -> 'Proximo': o nome da classe no Edge Impulse e no firmware."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", palavra)
                         if unicodedata.category(c) != "Mn")
    return sem_acento.capitalize()


# ---------------------------------------------------------------------------
# Download das falas
# ---------------------------------------------------------------------------
def arquivo_cache(texto, voz, vel, tom, final):
    f = "e" if final == "!" else "p"
    return PASTA_CACHE / texto.replace(" ", "_") / f"{voz}_v{vel:+d}_t{tom:+d}_{f}.mp3"


async def descobrir_vozes():
    try:
        import edge_tts
        vozes = await edge_tts.list_voices()
        achadas = sorted(v["ShortName"] for v in vozes if v.get("Locale") == "pt-BR")
        if achadas:
            return achadas
    except Exception as erro:
        print(f"Aviso: nao consegui listar as vozes ({erro}); usando a lista padrao.",
              file=sys.stderr)
    return VOZES_PADRAO


async def baixar_falas(pedidos):
    """pedidos: lista de (texto, voz, vel, tom, final). Baixa so o que falta no cache."""
    faltam = [p for p in pedidos if not arquivo_cache(*p).exists()]
    if not faltam:
        return
    try:
        import edge_tts
    except ImportError:
        sys.exit("Falta a biblioteca edge-tts. Rode: pip install edge-tts")

    limite = asyncio.Semaphore(4)
    feitos = 0

    async def uma(p):
        nonlocal feitos
        texto, voz, vel, tom, final = p
        destino = arquivo_cache(*p)
        destino.parent.mkdir(parents=True, exist_ok=True)
        async with limite:
            for tentativa in range(3):
                try:
                    fala = edge_tts.Communicate(texto.capitalize() + final, voz,
                                                rate=f"{vel:+d}%", pitch=f"{tom:+d}Hz")
                    dados = b""
                    async for parte in fala.stream():
                        if parte["type"] == "audio":
                            dados += parte["data"]
                    if dados:
                        destino.write_bytes(dados)
                        break
                except Exception:
                    await asyncio.sleep(1.5 * (tentativa + 1))
        feitos += 1
        print(f"\r  falas baixadas: {feitos}/{len(faltam)}", end="", file=sys.stderr)

    await asyncio.gather(*(uma(p) for p in faltam))
    print(file=sys.stderr)


# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------
def ler_fala(caminho):
    try:
        x, sr = sf.read(io.BytesIO(caminho.read_bytes()), dtype="float32", always_2d=True)
    except Exception as erro:
        raise RuntimeError(f"nao consegui ler {caminho.name}: {erro}. "
                           "Tente: pip install -U soundfile") from erro
    return x.mean(axis=1), sr


def reamostrar(x, sr, fator_vel=1.0):
    """Leva para 16 kHz. fator_vel > 1 deixa a fala mais rapida e mais aguda."""
    razao = Fraction(TAXA / (sr * fator_vel)).limit_denominator(200)
    return resample_poly(x, razao.numerator, razao.denominator).astype(np.float32)


def cortar_silencio(x):
    """Tira o silencio do comeco e do fim, com uma pequena margem."""
    quadro = TAXA // 100
    n = len(x) // quadro
    if n == 0:
        return x
    rms = np.sqrt((x[:n * quadro].reshape(n, quadro) ** 2).mean(axis=1))
    ativos = np.where(rms > max(0.03 * rms.max(), 1e-4))[0]
    if len(ativos) == 0:
        return x[:0]
    ini = max(0, ativos[0] - 3) * quadro
    fim = min(n, ativos[-1] + 6) * quadro
    y = x[ini:fim].copy()
    rampa = min(TAXA // 200, len(y) // 2)
    if rampa > 0:
        y[:rampa] *= np.linspace(0, 1, rampa)
        y[-rampa:] *= np.linspace(1, 0, rampa)
    return y


def montar_um_segundo(fala, sr, rng):
    """Fala crua -> 1 s exato, variando velocidade, posicao, volume e ruido de fundo."""
    fator = rng.uniform(0.92, 1.10)
    y = cortar_silencio(reamostrar(fala, sr, fator))
    limite = int(0.92 * TAXA)
    if len(y) > limite:
        extra = len(y) / limite
        if extra > 1.25:
            return None                  # nao cabe em 1 s sem distorcer
        y = cortar_silencio(reamostrar(fala, sr, fator * extra * 1.01))[:limite]
    if len(y) < int(0.15 * TAXA):
        return None                      # fala vazia ou cortada

    pico = np.abs(y).max()
    if pico > 0:
        y = y / pico * rng.uniform(0.25, 0.9)

    saida = np.random.default_rng(rng.getrandbits(32)).normal(
        0, 10 ** (rng.uniform(-62, -48) / 20), TAXA).astype(np.float32)
    inicio = rng.randint(0, TAXA - len(y))
    saida[inicio:inicio + len(y)] += y
    return np.clip(saida, -1, 1)


def gerar_classe(label, textos, quantidade, vozes, rng):
    """Gera `quantidade` audios sinteticos, sorteando entre os textos."""
    if quantidade <= 0:
        return 0
    todas = [(t, v, vel, tom, fim) for t in textos for v in vozes
             for vel in VELOCIDADES for tom in TONS for fim in FINAIS]
    rng.shuffle(todas)
    n_falas = min(len(todas), quantidade, MAX_FALAS_POR_PALAVRA * max(1, len(textos) // 4))
    por_texto = {}
    for p in todas:
        por_texto.setdefault(p[0], []).append(p)
    pedidos = []
    while len(pedidos) < n_falas:   # distribui as falas igualmente entre os textos
        for t in textos:
            if por_texto[t] and len(pedidos) < n_falas:
                pedidos.append(por_texto[t].pop())

    asyncio.run(baixar_falas(pedidos))

    falas = []
    for p in pedidos:
        arq = arquivo_cache(*p)
        if arq.exists() and arq.stat().st_size > 0:
            try:
                falas.append(ler_fala(arq))
            except RuntimeError as erro:
                print(f"Aviso: {erro}", file=sys.stderr)
    if not falas:
        print(f"Aviso: nenhuma fala sintetica disponivel para '{label}'.", file=sys.stderr)
        return 0

    pasta = PASTA_SAIDA / label
    pasta.mkdir(parents=True, exist_ok=True)
    feitos = tentativas = 0
    while feitos < quantidade and tentativas < quantidade * 5:
        x, sr = falas[tentativas % len(falas)]
        tentativas += 1
        y = montar_um_segundo(x, sr, rng)
        if y is None:
            continue
        sf.write(pasta / f"{label}.tts_{feitos:04d}.wav", y, TAXA, subtype="PCM_16")
        feitos += 1
    return feitos


def copiar_originais(label, pasta_origem, maximo, rng):
    """Copia os audios reais do MSWC, garantindo 1 s, 16 kHz e mono."""
    if not pasta_origem.is_dir():
        return 0
    arquivos = sorted(pasta_origem.glob("*.wav"))
    if len(arquivos) > maximo:
        arquivos = sorted(rng.sample(arquivos, maximo))
    pasta = PASTA_SAIDA / label
    pasta.mkdir(parents=True, exist_ok=True)
    n = 0
    for arq in arquivos:
        try:
            x, sr = sf.read(arq, dtype="float32", always_2d=True)
        except Exception:
            continue
        x = x.mean(axis=1)
        if sr != TAXA:
            x = reamostrar(x, sr)
        x = np.pad(x[:TAXA], (0, max(0, TAXA - len(x))))
        sf.write(pasta / f"{label}.orig_{n:04d}.wav", x, TAXA, subtype="PCM_16")
        n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description="Completa as palavras com voz sintetica.")
    ap.add_argument("--palavras", nargs="+", default=VOCABULARIO)
    ap.add_argument("--sem-desconhecido", action="store_true",
                    help="nao refaz a classe Desconhecido")
    ap.add_argument("--alvo", type=int, default=300, help="total de audios por comando")
    ap.add_argument("--max-reais", type=int, default=200,
                    help="teto de audios reais do MSWC por comando")
    ap.add_argument("--desc-reais", type=int, default=300)
    ap.add_argument("--desc-tts", type=int, default=150)
    ap.add_argument("--origem", type=Path, default=Path("dataset"),
                    help="pasta criada pelo coletar_dados.py")
    ap.add_argument("--semente", type=int, default=42)
    args = ap.parse_args()

    if not args.origem.is_dir():
        sys.exit(f"Nao achei {args.origem}/. Rode o coletar_dados.py antes ou use --origem.")

    rng = random.Random(args.semente)
    labels = [label_de(p) for p in args.palavras]
    if not args.sem_desconhecido:
        labels.append("Desconhecido")
    for label in labels:   # refaz so as classes pedidas
        if (PASTA_SAIDA / label).exists():
            shutil.rmtree(PASTA_SAIDA / label)

    vozes = asyncio.run(descobrir_vozes())
    print(f"Originais em: {args.origem}/   Vozes sinteticas: {', '.join(vozes)}\n", file=sys.stderr)

    resumo = []
    for palavra in args.palavras:
        label = label_de(palavra)
        print(f"[{label}]", file=sys.stderr)
        if not (args.origem / palavra).is_dir():
            print(f"Aviso: nao existe {args.origem}/{palavra}; '{label}' saira so com voz sintetica.",
                  file=sys.stderr)
        n_orig = copiar_originais(label, args.origem / palavra, min(args.alvo, args.max_reais), rng)
        n_tts = gerar_classe(label, [palavra], args.alvo - n_orig, vozes, rng)
        resumo.append((label, n_orig, n_tts))

    if not args.sem_desconhecido:
        print("[Desconhecido]", file=sys.stderr)
        n_orig = copiar_originais("Desconhecido", args.origem / "desconhecido", args.desc_reais, rng)
        n_tts = gerar_classe("Desconhecido", DISTRATORES, args.desc_tts, vozes, rng)
        resumo.append(("Desconhecido", n_orig, n_tts))

    print("\nResumo por classe:")
    print(f"  {'classe':<14} {'originais':>9} {'sinteticos':>10} {'total':>6}")
    for label, a, b in resumo:
        print(f"  {label:<14} {a:>9} {b:>10} {a + b:>6}")
    print(f"\nPastas prontas para o Edge Impulse em {PASTA_SAIDA.resolve()}")


if __name__ == "__main__":
    main()
