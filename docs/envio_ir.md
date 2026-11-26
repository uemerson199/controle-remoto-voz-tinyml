# Firmware `envio_ir`

Envia códigos infravermelhos de teste a partir de um menu no monitor serial. Serve para:

- conferir se o emissor (LEDs e transistor) alcança a TV, e de que distância;
- testar códigos que não estão no controle original, antes de colocá-los no [`controle_voz`](controle_voz.md);
- conferir um código capturado com o [`captura_ir`](captura_ir.md).

```
firmware/envio_ir/
├── platformio.ini      ESP32-S3 N16R8 + IRremoteESP8266
└── src/main.cpp        menu e envio
```

## Ligações

Só o emissor infravermelho (veja [hardware.md](hardware.md#emissor-infravermelho)):

```
5 V ── 22 Ω ── LED ── LED ── coletor do NPN
GPIO18 ── 1 kΩ ── base do NPN
emissor do NPN ── GND
```

## Uso

1. Abra `firmware/envio_ir` no VS Code com o PlatformIO e clique em **Upload**.
2. Abra o **Monitor** (115.200 baud) e aponte os LEDs para a TV.
3. Digite a tecla do código desejado. Não é preciso apertar Enter: cada tecla envia na hora.

```
Teste de envio de IR. Aponte o LED para a TV e digite uma tecla.

Tecla  Funcao                    Codigo       Origem
  p    Energia (alterna)         0x57E3E817   capturado
  +    Volume +                  0x57E3F00F   capturado
  -    Volume -                  0x57E308F7   capturado
  m    Mudo                      0x57E304FB   capturado
  w    Seta para cima            0x57E39867   capturado
  s    Seta para baixo           0x57E3CC33   capturado
  a    Seta para a esquerda      0x57E37887   capturado
  d    Seta para a direita       0x57E3B44B   capturado
  o    OK                        0x57E354AB   capturado
  1    HDMI 1                    0x57E3847B   candidato
  2    HDMI 2                    0x57E344BB   candidato
  3    HDMI 3                    0x57E3C43B   candidato
  v    AV                        0x57E3A45B   candidato
  t    Antena                    0x57E3D42B   candidato
  L    So ligar (variante A)     0x57E316E9   candidato
  l    So ligar (variante B)     0x57E36897   candidato
  k    So desligar               0x57E318E7   candidato
  ?    mostra este menu de novo
```

Cada envio confirma no monitor: `Enviado: Volume + (0x57E3F00F)`. Uma tecla fora do menu mostra um aviso; `?` mostra o menu de novo.

- **capturado:** copiado do controle original com o [`captura_ir`](captura_ir.md).
- **candidato:** código publicado para televisores TCL com Roku TV, que usam o mesmo endereço NEC da AOC. Na lista consultada, os códigos aparecem com os bits invertidos (por exemplo, `16E9` para o "só ligar" `0x57E36897`).

## Como funciona

- O menu é a tabela `CODIGOS` em `src/main.cpp`. Cada linha tem a tecla, o nome, o código de 32 bits e se ele foi capturado ou é candidato.
- O envio usa `IRsend::sendNEC(codigo, 32)` da biblioteca [IRremoteESP8266](https://github.com/crankyoldgit/IRremoteESP8266). Ela gera a portadora de 38 kHz no próprio pino e monta o quadro NEC:
  - um cabeçalho de 9 ms de luz e 4,5 ms de pausa;
  - 32 bits, cada um com 562,5 µs de luz seguidos de uma pausa de 562,5 µs (bit 0) ou 1.687,5 µs (bit 1);
  - um pulso final.
- O código fica escrito na ordem de bits usada pela biblioteca, com o bit mais significativo primeiro. É a mesma ordem que o [`captura_ir`](captura_ir.md) imprime, então um código capturado pode ser copiado para cá sem conversão.

## Resultado dos testes na TV AOC

Todos os candidatos testados funcionaram:

- HDMI 1, 2 e 3;
- AV;
- antena;
- "só desligar" (`0x57E318E7`);
- "só ligar" variante B (`0x57E36897`).

A variante A de "só ligar" (`0x57E316E9`) não foi testada.

Os códigos discretos de ligar e desligar evitam o problema do código de energia alternado: com ele, o firmware precisaria saber se a TV está ligada. Por isso, o `controle_voz` usa `TV_LIGAR = 0x57E36897` e `TV_DESLIGAR = 0x57E318E7`.

Com o driver de transistor e dois LEDs, o alcance foi de cerca de 3 m em um teste informal. Com um LED ligado direto no pino, só funcionava a curta distância.

## Adicionar códigos

Inclua uma linha na tabela `CODIGOS`:

```cpp
{'x', "Nome do botao", 0x57E3XXXX, false},
```

A tecla precisa ser única. Para outro protocolo, troque `emissor.sendNEC` pela função correspondente da IRremoteESP8266 (por exemplo, `sendSony` ou `sendRC5`).

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| a TV não reage a nenhum código | LED invertido, transistor errado ou LED queimado | conferir a perna longa (anodo) no lado do resistor; olhar o LED pela câmera do celular ao enviar (a luz infravermelha aparece como um brilho roxo) |
| funciona só de muito perto | corrente baixa no LED | conferir o driver com transistor e o resistor de 22 Ω |
| um código capturado não funciona | protocolo diferente de NEC ou captura incompleta | conferir a coluna `protocolo` do `captura_ir`; usar a função de envio do protocolo certo |
| nada aparece no monitor | velocidade errada | usar 115.200 baud |
