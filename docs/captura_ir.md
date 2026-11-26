# Firmware `captura_ir`

Lê os códigos infravermelhos dos controles originais com o receptor KY-022 e imprime cada um como uma linha CSV. Foi assim que os códigos da TV e do receptor em `firmware/controle_voz/src/codigos_ir.h` foram obtidos.

```
firmware/captura_ir/
├── platformio.ini      ESP32-S3 N16R8 + IRremoteESP8266
└── src/main.cpp        recepção e impressão em CSV
```

## Ligações

| KY-022 | ESP32-S3 |
|---|---|
| S (sinal) | GPIO4 |
| + (pino do meio) | 3V3 |
| − | GND |

Use 3V3 e não 5 V, para o sinal chegar à ESP32 no nível de tensão correto.

## Uso

1. Abra `firmware/captura_ir` no VS Code com o PlatformIO e clique em **Upload**.
2. Abra o **Monitor** (115.200 baud). Aparece o cabeçalho do CSV.
3. Aponte o controle original para o KY-022, a uns 10 a 30 cm, e aperte **um botão de cada vez**, sem segurar.
4. Anote qual botão gerou cada linha.
5. Copie as linhas do monitor para um arquivo `codigos_ir.csv` e preencha as colunas `aparelho` e `botao`.

Para salvar direto em arquivo, use o monitor do PlatformIO com registro:

```bash
pio device monitor -b 115200 | tee codigos_ir.csv
```

## Saída

```
n,aparelho,botao,protocolo,bits,codigo,endereco,comando,tempos_us
1,,,NEC,32,0x57E3F00F,0xC7EA,0xF,"9000 4500 560 560 560 1690 ..."
```

| Coluna | Conteúdo |
|---|---|
| `n` | número da captura |
| `aparelho`, `botao` | vazias, para você preencher |
| `protocolo` | protocolo reconhecido pela IRremoteESP8266 (`NEC`, `SONY`, `SAMSUNG`, `UNKNOWN`...) |
| `bits` | tamanho do código |
| `codigo` | valor do código, na ordem de bits da biblioteca; é o que vai em `codigos_ir.h` e no [`envio_ir`](envio_ir.md) |
| `endereco`, `comando` | campos do protocolo, quando ele os define |
| `tempos_us` | tempos brutos em microssegundos (luz, pausa, luz...), para reenviar até um protocolo desconhecido com `sendRaw` |

Os tempos do exemplo acima são ilustrativos; os reais variam alguns microssegundos de um controle para outro.

## Como funciona

| Ajuste | Valor | Para quê |
|---|---|---|
| `PINO_RECEPTOR` | 4 | entrada do KY-022 |
| `TAMANHO_BUFFER` | 1024 | quantas transições cabem em uma captura (suficiente para códigos longos de ar-condicionado) |
| `TEMPO_FIM_MS` | 50 | uma pausa maior que esta marca o fim do código |
| `setUnknownThreshold(12)` | 12 pulsos | descarta rajadas curtas de luz ambiente (lâmpadas, sol) que viriam como `UNKNOWN` |

A cada código recebido:

1. a IRremoteESP8266 decodifica o protocolo, o valor, o endereço e o comando;
2. se for uma **repetição** (botão segurado), nada é impresso;
3. senão, o firmware imprime a linha CSV com os tempos brutos (cada valor do buffer multiplicado por `kRawTick`, a resolução da biblioteca, para dar microssegundos);
4. se o código for maior que o buffer, a linha termina com `INCOMPLETO`.

### Endereço e código no protocolo NEC

O protocolo NEC manda 32 bits: endereço (16 bits) e comando (8 bits seguidos do seu complemento). A biblioteca mostra o valor completo com o bit mais significativo primeiro. Por isso, o endereço `0xC7EA` da TV aparece como prefixo `0x57E3` no código: são os mesmos bits em ordem inversa (`0xEA` → `0x57`, `0xC7` → `0xE3`).

O `controle_voz` usa esses prefixos (`PREFIXO_TV`, `PREFIXO_RECEPTOR`) para reconhecer e ignorar os próprios envios quando o KY-022 os capta.

## Códigos obtidos neste projeto

**TV AOC Roku TV:** NEC, 32 bits, endereço `0xC7EA` (prefixo `0x57E3`).

| Botão | Código |
|---|---|
| Energia (alterna) | `0x57E3E817` |
| Volume + | `0x57E3F00F` |
| Volume − | `0x57E308F7` |
| Mudo (alterna) | `0x57E304FB` |
| Setas cima / baixo / esquerda / direita | `0x57E39867` / `0x57E3CC33` / `0x57E37887` / `0x57E3B44B` |
| OK | `0x57E354AB` |
| Home | `0x57E3C03F` |
| Voltar | `0x57E36699` |
| Play/Pause | `0x57E332CD` |

**Receptor (TV Box):** NEC, 32 bits, endereço `0xEF06` (prefixo `0x60F7`).

| Botão | Código |
|---|---|
| Energia (alterna) | `0x60F73BC4` |
| Canal + / Canal − | `0x60F753AC` / `0x60F74BB4` |
| Volume + / Volume − | `0x60F7837C` / `0x60F79966` |
| OK | `0x60F7738C` |
| Mudo | `0x60F739C6` |
| Voltar | `0x60F7A35C` |

**Controlinho de ativação ("Car mp3"):** NEC padrão, endereço `0x00`. O botão PLAY/PAUSE envia `0xFFC23D` (os 32 bits são `0x00FFC23D`), que é o `CODIGO_BOTAO_IR` do `controle_voz`.

Como os endereços são diferentes, cada aparelho obedece só aos próprios códigos, mesmo recebendo todos.

Os códigos discretos "só ligar" (`0x57E36897`), "só desligar" (`0x57E318E7`) e de entrada (HDMI, AV, antena) **não estão** no controle original. Eles vieram de uma lista publicada para televisores TCL com Roku TV e foram testados com o [`envio_ir`](envio_ir.md).

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| nada aparece ao apertar o controle | fiação ou pilha do controle | conferir S no GPIO4 e 3V3; testar o controle pela câmera do celular |
| linhas `UNKNOWN` sem apertar nada | luz ambiente forte | afastar de lâmpadas e da janela |
| o mesmo botão dá códigos diferentes | controle com bit de alternância (RC5, RC6) | normal nesses protocolos; use o primeiro valor e confira com o `envio_ir` |
| `INCOMPLETO` | código maior que o buffer | aumentar `TAMANHO_BUFFER` |
