#!/usr/bin/env python3
"""Roda uma bateria de testes com a placa (firmware controle_voz) e gera o relatorio.

Documentacao: docs/relatorio.md
"""

import argparse
import datetime as dt
import glob
import re
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

VELOCIDADE = 115200
JANELA_ANOTACAO_S = 8      # evento ate 8 s depois de uma anotacao conta como provocado
TEMPO_PARA_FALAR = 5       # igual a TESTE_TEMPO_MS do firmware
VERDE, VERMELHO, AMARELO, NEGRITO, FIM = "\033[92m", "\033[91m", "\033[93m", "\033[1m", "\033[0m"

RE_PEDIDO = re.compile(r"\[(\d+)/(\d+)\] Fale agora: (\S+)")
RE_RESULTADO = re.compile(r"pedido (\S+) -> reconhecido (\S+)\s+\[([^\]]+)\]")
RE_STATUS = re.compile(r"nivel\s+(\d+) \(fundo\s+(\d+)\) \| (\S+)\s+([\d.]+) \| (.*)")
RE_COMANDO = re.compile(r">>> COMANDO: (\S+) \(pontos ([\d.]+) em (\d+) janelas"
                        r"(?:; segundo (\S+) ([\d.]+); desconhecido ([\d.]+))?\)?(?: -> (.*))?")
RE_ATIVADO = re.compile(r">>> ATIVADO por (\S+) \(pontos ([\d.]+)")
RE_IGNORADO = re.compile(r"(\S+) ignorado \(pontos ([\d.]+)")
RE_DESCARTE = re.compile(r"fala descartada em (\d+) janelas: melhor comando (\S+) com ([\d.]+), "
                         r"desconhecido com ([\d.]+)")
RE_FALA = re.compile(r"fala inteira, (\d+) ms")


# ---------------------------------------------------------------------------
# Comunicacao com a placa
# ---------------------------------------------------------------------------
def achar_porta():
    portas = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
    if not portas:
        sys.exit("Nao achei a placa (/dev/ttyUSB* ou /dev/ttyACM*). Ela esta ligada no USB?")
    return portas[0]


def abrir(porta):
    try:
        import serial
    except ImportError:
        sys.exit("Falta o pyserial. Ative o venv e rode: pip install pyserial")
    try:
        ser = serial.Serial(porta, VELOCIDADE, timeout=0.2)
    except Exception as erro:
        sys.exit(f"Nao consegui abrir {porta}: {erro}\n"
                 "Feche o monitor serial do VS Code. Se for permissao: "
                 f"sudo chmod a+rw {porta}")
    # reinicia a placa (como o esptool) para capturar o cabecalho com a configuracao
    try:
        ser.dtr = False
        ser.rts = True
        time.sleep(0.15)
        ser.rts = False
    except Exception:
        pass
    return ser


class Registro:
    """Guarda cada linha com o tempo desde o inicio e grava no log ao mesmo tempo."""

    def __init__(self, arquivo):
        self.inicio = time.time()
        self.linhas = []          # (t, origem, texto); origem = "placa" ou "voce"
        self.arq = open(arquivo, "w", encoding="utf-8")

    def add(self, origem, texto):
        t = time.time() - self.inicio
        self.linhas.append((t, origem, texto))
        self.arq.write(f"{t:9.2f} {'>>' if origem == 'voce' else '  '} {texto}\n")
        self.arq.flush()

    def fechar(self):
        self.arq.close()


def ler_log(caminho):
    linhas = []
    for bruta in Path(caminho).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\s*([\d.]+) (>>|  ) (.*)", bruta)
        if m:
            linhas.append((float(m.group(1)), "voce" if m.group(2) == ">>" else "placa", m.group(3)))
    return linhas


def ler_linha(ser):
    bruto = ser.readline()
    if not bruto:
        return None
    return bruto.decode("utf-8", errors="replace").rstrip("\r\n")


def esperar_pronto(ser, reg, segundos=20):
    fim = time.time() + segundos
    while time.time() < fim:
        linha = ler_linha(ser)
        if linha is None:
            continue
        reg.add("placa", linha)
        print(linha)
        if "Pronto" in linha or "MODO DE TESTE" in linha:
            return True
        if "ERRO" in linha:
            sys.exit("A placa reportou um erro ao iniciar. Veja a linha acima.")
    return False


def rodar_teste(ser, reg, reps):
    ser.write(f"T{reps}\n".encode())
    print(f"\n{NEGRITO}Como funciona:{FIM} espere aparecer {VERDE}{NEGRITO}FALE AGORA{FIM} (com um bipe e o\n"
          f"LED da placa verde). Fale a palavra UMA vez e fique quieto. Quando aparecer\n"
          f"{AMARELO}aguarde{FIM} (LED apagado), nao fale. Ctrl+C interrompe.\n")
    print(f"{AMARELO}Prepare-se: o primeiro pedido vem em 3 segundos...{FIM}")
    pedido_em, total = None, "?"
    try:
        while True:
            linha = ler_linha(ser)
            if pedido_em is not None:
                resta = max(0, TEMPO_PARA_FALAR - int(time.time() - pedido_em))
                print(f"\r   {VERDE}falando... {resta} s{FIM}   ", end="", flush=True)
            if linha is None:
                continue
            reg.add("placa", linha)
            m = RE_PEDIDO.search(linha)
            if m:
                total = m.group(2)
                print(f"\a\n{VERDE}{NEGRITO}[{m.group(1)}/{total}]  FALE AGORA:  "
                      f"{m.group(3).upper()}{FIM}")
                pedido_em = time.time()
                continue
            m = RE_RESULTADO.search(linha)
            if m:
                pedido_em = None
                if m.group(3) == "CERTO":
                    res = f"{VERDE}certo{FIM}"
                elif m.group(2) == "nada":
                    res = f"{VERMELHO}nao ouviu nada{FIM}"
                else:
                    res = f"{VERMELHO}errado: entendeu {m.group(2)}{FIM}"
                print(f"\r   {res}.  {AMARELO}aguarde, nao fale...{FIM}        ")
                continue
            if "FIM DO TESTE" in linha:
                print(f"\n{NEGRITO}Teste concluido.{FIM}")
                break
    except KeyboardInterrupt:
        print("\nTeste interrompido; o relatorio sai com o que foi feito.")


def rodar_livre(ser, reg):
    print(f"\n{NEGRITO}Uso livre.{FIM} Diga \"Controle\" e, quando aparecer {VERDE}ATIVO{FIM} (bipe e LED\n"
          "verde), fale o comando. Depois de falar, digite aqui o que voce disse e aperte\n"
          "Enter (ou so Enter). Ctrl+C encerra e gera o relatorio.\n")
    print(f"{AMARELO}dormindo: diga \"Controle\" para ativar{FIM}")

    def teclado():
        for texto in sys.stdin:
            reg.add("voce", texto.strip() or "(falei)")

    threading.Thread(target=teclado, daemon=True).start()
    try:
        while True:
            linha = ler_linha(ser)
            if linha is None:
                continue
            reg.add("placa", linha)
            hora = f"[{dt.datetime.now():%H:%M:%S}]"
            if "ATIVADO" in linha:
                print(f"\a{hora} {VERDE}{NEGRITO}ATIVO: fale o comando agora (6 s){FIM}")
            elif "COMANDO" in linha:
                print(f"{hora} {VERDE}{linha.strip()}{FIM}")
            elif "ignorado" in linha:
                print(f"{hora} {AMARELO}{linha.strip()}{FIM}")
            elif "esgotado" in linha:
                print(f"{hora} {AMARELO}dormindo: diga \"Controle\" para ativar{FIM}")
    except KeyboardInterrupt:
        print("\nEncerrado.")


# ---------------------------------------------------------------------------
# Analise
# ---------------------------------------------------------------------------
def cabecalho(linhas):
    info = {}
    for _, origem, texto in linhas:
        if origem != "placa":
            continue
        for chave in ("Modelo:", "MODELO", "CLASSES", "CONFIG"):
            if texto.startswith(chave) and chave not in info:
                info[chave] = texto
    return info


def resumo_status(trecho):
    """Niveis, fundo e duracoes vistos num trecho de linhas da placa."""
    niveis, fundos, duracoes, vistos = [], [], [], []
    for _, _, texto in trecho:
        m = RE_STATUS.search(texto)
        if not m:
            continue
        niveis.append(int(m.group(1)))
        fundos.append(int(m.group(2)))
        m2 = RE_FALA.search(m.group(5))
        if m2:
            duracoes.append(int(m2.group(1)))
            vistos.append(f"{m.group(3)} {float(m.group(4)):.2f}")
    return niveis, fundos, duracoes, vistos


def analisar_teste(linhas):
    tentativas, atual = [], None
    for item in linhas:
        _, origem, texto = item
        if origem != "placa":
            continue
        m = RE_PEDIDO.search(texto)
        if m:
            atual = {"pedido": m.group(3), "linhas": []}
            continue
        if atual is None:
            continue
        atual["linhas"].append(item)
        m = RE_RESULTADO.search(texto)
        if m:
            atual["reconhecido"] = m.group(2)
            atual["veredito"] = m.group(3)
            tentativas.append(atual)
            atual = None
    return tentativas


def detalhe_tentativa(t):
    niveis, fundos, duracoes, vistos = resumo_status(t["linhas"])
    partes = []
    for _, _, texto in t["linhas"]:
        m = RE_COMANDO.search(texto)
        if m:
            p = f"decidiu {m.group(1)} com {m.group(2)} pts em {m.group(3)} janelas"
            if m.group(4):
                p += f", 2o {m.group(4)} {m.group(5)}, desconhecido {m.group(6)}"
            partes.append(p)
        m = RE_DESCARTE.search(texto)
        if m:
            partes.append(f"descartou ({m.group(2)} {m.group(3)} x desconhecido {m.group(4)}, "
                          f"{m.group(1)} janelas)")
    nivel = max(niveis) if niveis else 0
    fundo = int(statistics.median(fundos)) if fundos else 0
    texto = f"pico {nivel}, fundo {fundo}"
    if duracoes:
        texto += f", fala {min(duracoes)}-{max(duracoes)} ms"
    if vistos:
        texto += f"; janelas inteiras: {', '.join(vistos[:6])}"
    if partes:
        texto += "; " + "; ".join(partes)
    elif not niveis:
        texto += "; nenhuma linha de nivel"
    return texto, nivel, fundo


def relatorio_teste(linhas):
    tent = analisar_teste(linhas)
    out = []
    if not tent:
        out.append("Nenhuma tentativa completa no log.")
        return out
    palavras = []
    for t in tent:
        if t["pedido"] not in palavras:
            palavras.append(t["pedido"])
    matriz = defaultdict(Counter)
    for t in tent:
        matriz[t["pedido"]][t["reconhecido"]] += 1
    certas = sum(1 for t in tent if t["veredito"] == "CERTO")
    nada = sum(1 for t in tent if t["reconhecido"] == "nada")
    erradas = len(tent) - certas - nada
    out.append(f"## Resultado: {certas}/{len(tent)} certas ({100 * certas / len(tent):.0f}%), "
               f"{erradas} trocadas por outro comando, {nada} sem resposta\n")

    out.append("| Palavra | Tentativas | Certas | Trocadas | Sem resposta | Trocou por |")
    out.append("|---|---|---|---|---|---|")
    for p in sorted(palavras, key=lambda p: matriz[p][p] / max(1, sum(matriz[p].values()))):
        tot = sum(matriz[p].values())
        trocas = {k: v for k, v in matriz[p].items() if k not in (p, "nada")}
        out.append(f"| {p} | {tot} | {matriz[p][p]} | {sum(trocas.values())} | {matriz[p]['nada']} | "
                   f"{', '.join(f'{k} ({v})' for k, v in trocas.items()) or '-'} |")

    colunas = palavras + sorted({r for c in matriz.values() for r in c} - set(palavras) - {"nada"}) + ["nada"]
    out.append("\n### Matriz de confusão (linha = pedido, coluna = reconhecido)\n")
    out.append("| pedido | " + " | ".join(colunas) + " |")
    out.append("|---" * (len(colunas) + 1) + "|")
    for p in palavras:
        out.append(f"| {p} | " + " | ".join(str(matriz[p][c] or "") for c in colunas) + " |")

    out.append("\n### Tentativas com erro\n")
    erros = [t for t in tent if t["veredito"] != "CERTO"]
    if not erros:
        out.append("Nenhuma.")
    picos_certos = []
    for t in tent:
        texto, pico, _ = detalhe_tentativa(t)
        t["texto"] = texto
        if t["veredito"] == "CERTO":
            picos_certos.append(pico)
    for t in erros:
        out.append(f"- **{t['pedido']} → {t['reconhecido']}**: {t['texto']}")
    if picos_certos:
        out.append(f"\nPico mediano das falas certas: {int(statistics.median(picos_certos))}.")

    out.append("\n### Todas as tentativas\n")
    for i, t in enumerate(tent, 1):
        out.append(f"{i}. {t['pedido']} → {t['reconhecido']} [{t['veredito']}]: {t['texto']}")
    return out


def relatorio_livre(linhas):
    notas = [t for t, origem, _ in linhas if origem == "voce"]
    eventos = []
    for t, origem, texto in linhas:
        if origem != "placa":
            continue
        for tipo, rx in (("COMANDO", RE_COMANDO), ("ATIVADO", RE_ATIVADO), ("ignorado", RE_IGNORADO)):
            m = rx.search(texto)
            if m:
                provocado = any(0 <= t - n <= JANELA_ANOTACAO_S for n in notas)
                eventos.append({"t": t, "tipo": tipo, "nome": m.group(1), "pontos": m.group(2),
                                "provocado": provocado, "texto": texto.strip()})
    duracao = (linhas[-1][0] - linhas[0][0]) / 60 if linhas else 0
    out = [f"## Uso livre: {duracao:.1f} minutos, {len(notas)} falas anotadas por você\n"]
    out.append("| Evento | Provocado (perto de anotação) | Sozinho | Sozinho por hora |")
    out.append("|---|---|---|---|")
    for tipo in ("ATIVADO", "COMANDO", "ignorado"):
        ev = [e for e in eventos if e["tipo"] == tipo]
        soz = sum(1 for e in ev if not e["provocado"])
        por_hora = soz / (duracao / 60) if duracao > 0 else 0
        out.append(f"| {tipo} | {len(ev) - soz} | {soz} | {por_hora:.1f} |")

    sozinhos = [e for e in eventos if not e["provocado"]]
    out.append("\n### Disparos sem anotação sua (prováveis falsos)\n")
    if not sozinhos:
        out.append("Nenhum.")
    for e in sozinhos:
        out.append(f"- {e['t'] / 60:5.1f} min, {e['tipo']} {e['nome']} ({e['pontos']} pts): `{e['texto']}`")
    cont = Counter(e["nome"] for e in sozinhos)
    if cont:
        out.append("\nClasses que mais disparam sozinhas: "
                   + ", ".join(f"{k} ({v})" for k, v in cont.most_common()))

    out.append("\n### Suas anotações e o que a placa fez em seguida\n")
    for t, origem, texto in linhas:
        if origem != "voce":
            continue
        depois = [e for e in eventos if 0 <= e["t"] - t <= JANELA_ANOTACAO_S]
        resp = "; ".join(f"{e['tipo']} {e['nome']}" for e in depois) or "nada"
        out.append(f"- {t / 60:5.1f} min, você: \"{texto}\" → {resp}")

    _, fundos, _, _ = resumo_status(linhas)
    if fundos:
        out.append(f"\nFundo estimado pela placa: mediana {int(statistics.median(fundos))}, "
                   f"mínimo {min(fundos)}, máximo {max(fundos)}.")
    return out


def montar_relatorio(linhas, cenario, tipo, destino):
    cab = cabecalho(linhas)
    out = [f"# Relatório da bateria de testes: {cenario}\n",
           f"- Gerado em: {dt.datetime.now():%d/%m/%Y %H:%M}",
           f"- Tipo: {'teste com gabarito' if tipo == 1 else 'uso livre'}"]
    for chave in ("Modelo:", "MODELO", "CLASSES", "CONFIG"):
        if chave in cab:
            out.append(f"- `{cab[chave]}`")
    if "CONFIG" not in cab:
        out.append("- (sem linha CONFIG: firmware anterior à v11, ou a placa não reiniciou)")
    out.append("")
    out += relatorio_teste(linhas) if tipo == 1 else relatorio_livre(linhas)
    Path(destino).write_text("\n".join(out) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Inicio
# ---------------------------------------------------------------------------
def perguntar(texto, padrao):
    try:
        resp = input(f"{texto} [{padrao}]: ").strip()
    except EOFError:
        resp = ""
    return resp or padrao


def main():
    ap = argparse.ArgumentParser(description="Bateria de testes com relatorio.")
    ap.add_argument("--porta", default=None)
    ap.add_argument("--log", default=None, help="refaz o relatorio a partir de um log_completo.txt")
    ap.add_argument("--cenario", default=None)
    ap.add_argument("--tipo", type=int, choices=(1, 2), default=None)
    args = ap.parse_args()

    if args.log:
        linhas = [x for x in ler_log(args.log) if not x[2].startswith("CENARIO ")]
        tipo = args.tipo or (1 if any(RE_PEDIDO.search(x[2]) for x in linhas) else 2)
        destino = Path(args.log).with_name("relatorio.md")
        montar_relatorio(linhas, args.cenario or Path(args.log).parent.name, tipo, destino)
        print(f"Relatorio refeito: {destino.resolve()}")
        return

    cenario = args.cenario or perguntar("Descreva o cenario (ex.: TV desligada, 1 m)", "sem descricao")
    tipo = args.tipo or int(perguntar("Tipo: 1 = teste com gabarito, 2 = uso livre", "1"))
    reps = int(perguntar("Repeticoes por palavra (1 a 10)", "3")) if tipo == 1 else 0

    nome = re.sub(r"[^a-zA-Z0-9]+", "_", cenario).strip("_")[:40] or "teste"
    pasta = Path("relatorios") / f"{dt.datetime.now():%Y%m%d_%H%M}_{nome}"
    pasta.mkdir(parents=True, exist_ok=True)
    reg = Registro(pasta / "log_completo.txt")
    reg.add("voce", f"CENARIO {cenario}")

    porta = args.porta or achar_porta()
    print(f"Abrindo {porta} e reiniciando a placa...")
    ser = abrir(porta)
    if not esperar_pronto(ser, reg):
        print("Aviso: nao vi a mensagem 'Pronto' da placa; seguindo mesmo assim.")
    try:
        rodar_teste(ser, reg, reps) if tipo == 1 else rodar_livre(ser, reg)
    finally:
        ser.close()
        reg.fechar()

    linhas = [x for x in reg.linhas if not x[2].startswith("CENARIO ")]
    montar_relatorio(linhas, cenario, tipo, pasta / "relatorio.md")
    print(f"\nRelatorio: {(pasta / 'relatorio.md').resolve()}")


if __name__ == "__main__":
    main()
