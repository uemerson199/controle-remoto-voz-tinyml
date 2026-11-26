#!/usr/bin/env python3
"""Grava palavras e som de fundo pelo microfone da placa (firmware gravador_voz).

Documentacao: docs/gravar.md
"""

import argparse
import base64
import glob
import sys
import time
import unicodedata
import wave
from datetime import datetime
from pathlib import Path

PALAVRAS = ["ligar", "desligar", "aumentar", "diminuir", "proximo",
            "voltar", "mudar", "silencio", "confirmar", "controle"]
TAXA = 16000


def label_de(palavra):
    """'próximo' -> 'Proximo': o nome da classe no Edge Impulse e no firmware."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", palavra)
                         if unicodedata.category(c) != "Mn")
    return sem_acento.capitalize()


def achar_porta():
    portas = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
    if not portas:
        sys.exit("Nao achei a placa (/dev/ttyUSB* ou /dev/ttyACM*). Informe com --porta.")
    return portas[0]


def abrir(porta):
    try:
        import serial
    except ImportError:
        sys.exit("Falta a biblioteca pyserial. Rode: pip install pyserial")
    s = serial.Serial()
    s.port = porta
    s.baudrate = 921600
    s.timeout = 0.5
    s.dtr = False          # nao segura a placa em reset
    s.rts = False
    try:
        s.open()
    except Exception as erro:
        sys.exit(f"Nao consegui abrir {porta}: {erro}\n"
                 "Feche o monitor serial do PlatformIO e confira a porta (--porta).")
    return s


def ler_linha(s, prazo):
    """Devolve a proxima linha que comeca com @@, ou None se o prazo acabar."""
    while time.time() < prazo:
        linha = s.readline().decode("ascii", errors="replace").strip()
        if linha.startswith("@@"):
            return linha
    return None


def esperar_pronto(s):
    prazo = time.time() + 8
    while time.time() < prazo:
        s.write(b"P\n")
        linha = ler_linha(s, time.time() + 1.5)
        if linha == "@@PRONTO":
            s.reset_input_buffer()
            return
    sys.exit("A placa nao respondeu. Confira se o firmware gravador_voz esta gravado nela.")


def receber_audio(s, tempo_max):
    """Le uma resposta @@AUDIO ... @@FIM. Devolve (bytes, info) ou (None, motivo)."""
    linha = ler_linha(s, time.time() + tempo_max)
    if linha is None:
        return None, "sem resposta da placa"
    if not linha.startswith("@@AUDIO"):
        return None, linha[2:].lower()
    partes = linha.split()
    esperado = int(partes[1]) * 2
    info = dict(p.split("=") for p in partes[2:] if "=" in p)
    dados = bytearray()
    prazo = time.time() + 20 + esperado / 40000
    while True:
        linha = ler_linha(s, prazo)
        if linha is None:
            return None, "transmissao interrompida"
        if linha == "@@FIM":
            break
        if linha.startswith("@@D "):
            try:
                dados += base64.b64decode(linha[4:])
            except Exception:
                return None, "linha corrompida na transmissao"
    if len(dados) != esperado:
        return None, f"chegaram {len(dados)} bytes de {esperado}"
    return bytes(dados), info


def salvar_wav(caminho, dados):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(caminho), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(dados)


def gravar_palavras(s, palavras, repeticoes, saida, carimbo):
    print(f"\nVou pedir {len(palavras)} palavra(s), {repeticoes} vezes cada.")
    print("Fale uma vez, em volume normal, depois que o pedido aparecer. Ctrl+C para parar.\n")
    for palavra in palavras:
        label = label_de(palavra)
        feitas = falhas = 0
        while feitas < repeticoes:
            print(f"  Fale: {palavra.upper():<10} ({feitas + 1}/{repeticoes}) ", end="", flush=True)
            s.reset_input_buffer()
            s.write(b"G\n")
            dados, info = receber_audio(s, 10)
            if dados is None:
                falhas += 1
                print(f"-> nao captou ({info}); de novo")
                if falhas >= 5:
                    print("     Dica: fale mais perto ou mais alto; se houver som de fundo, abaixe.")
                    falhas = 0
                continue
            falhas = 0
            salvar_wav(saida / label / f"{label}.rec_{carimbo}_{feitas:03d}.wav", dados)
            aviso = "  ATENCAO: saturou, fale mais longe" if int(info.get("pico", 0)) >= 32000 else ""
            print(f"-> ok (pico {info.get('pico')}, {info.get('duracao')} ms){aviso}")
            feitas += 1
            time.sleep(0.6)
        print()


def gravar_ruido(s, segundos, label, saida, carimbo):
    print(f"\nGravando {segundos} s de som de fundo como '{label}'. Nao fale.")
    n = 0
    restante = segundos
    while restante > 0:
        bloco = min(30, restante)
        print(f"  gravando {bloco} s ...", end="", flush=True)
        s.reset_input_buffer()
        s.write(f"R {bloco}\n".encode())
        dados, info = receber_audio(s, bloco + 15)
        if dados is None:
            print(f" falhou ({info})")
            return
        for i in range(0, len(dados) - TAXA * 2 + 1, TAXA * 2):   # pedacos de 1 s
            salvar_wav(saida / label / f"{label}.rec_{carimbo}_{n:04d}.wav", dados[i:i + TAXA * 2])
            n += 1
        print(f" ok (pico {info.get('pico')})")
        restante -= bloco
    print(f"\n{n} arquivos de 1 s salvos.")


def main():
    ap = argparse.ArgumentParser(description="Grava palavras e ruido pela placa.")
    ap.add_argument("--porta", default=None, help="padrao: a primeira /dev/ttyUSB* ou /dev/ttyACM*")
    ap.add_argument("--palavras", nargs="+", default=PALAVRAS)
    ap.add_argument("--repeticoes", type=int, default=30)
    ap.add_argument("--ruido", type=int, default=0, metavar="SEGUNDOS",
                    help="em vez de palavras, grava este tempo de som de fundo")
    ap.add_argument("--label", default="ruido_tv", help="nome da pasta usada com --ruido")
    ap.add_argument("--saida", type=Path, default=Path("gravacoes"))
    args = ap.parse_args()

    s = abrir(args.porta or achar_porta())
    esperar_pronto(s)
    carimbo = datetime.now().strftime("%m%d_%H%M%S")
    try:
        if args.ruido > 0:
            gravar_ruido(s, args.ruido, args.label, args.saida, carimbo)
        else:
            gravar_palavras(s, [p.lower() for p in args.palavras], args.repeticoes,
                            args.saida, carimbo)
    except KeyboardInterrupt:
        print("\nInterrompido.")
    finally:
        s.close()
    print(f"Gravacoes em: {args.saida.resolve()}")


if __name__ == "__main__":
    main()
