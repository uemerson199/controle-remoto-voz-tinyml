# Hardware

![Esquema elétrico](img/esquema_eletrico.png)

## Componentes

| Ref. | Componente | Observação |
|---|---|---|
| — | ESP32-S3 N16R8 (DevKitC-1 ou compatível) | 16 MB de flash, 8 MB de PSRAM; alimentada pela USB (5 V) |
| — | INMP441 | microfone MEMS digital, saída I2S de 24 bits |
| D1, D2 | LEDs infravermelhos de 940 nm | em série |
| Q1 | transistor NPN de uso geral (BC337, 2N2222 ou similar) | aciona os LEDs |
| R1 | resistor de 22 Ω | limita a corrente dos LEDs |
| R2 | resistor de 1 kΩ | resistor de base de Q1 |
| — | KY-022 | receptor infravermelho de 38 kHz |
| S1 | botão de pressão | ativação sem voz |

## Ligações

### Microfone INMP441

| INMP441 | ESP32-S3 | Observação |
|---|---|---|
| VDD | 3V3 | |
| GND | GND | |
| SCK | GPIO42 | relógio de bit do I2S |
| WS | GPIO41 | seleção de canal (word select) |
| SD | GPIO40 | dados |
| L/R | GND | o microfone transmite no canal **esquerdo** |

### Emissor infravermelho

```
5 V ── R1 (22 Ω) ── D1 ── D2 ── coletor de Q1
GPIO18 ── R2 (1 kΩ) ── base de Q1
emissor de Q1 ── GND
```

A corrente dos LEDs vem dos 5 V da USB e passa pelo transistor, e não pelo pino do microcontrolador. Com esse driver, o alcance foi de cerca de 3 m em um teste informal.

Ligue a perna **longa** (anodo) de cada LED no lado de R1 e a **curta** (catodo) no lado do transistor.

### Receptor infravermelho KY-022

| KY-022 | ESP32-S3 |
|---|---|
| S (sinal) | GPIO4 |
| + (pino do meio) | **3V3** |
| − | GND |

Use 3V3 e não 5 V, para o sinal chegar à ESP32 no nível de tensão correto.

O KY-022 tem dois usos:

- no firmware [`captura_ir`](captura_ir.md), para ler os códigos dos controles originais;
- no firmware [`controle_voz`](controle_voz.md), para receber o botão de um controlinho infravermelho ("Car mp3", PLAY/PAUSE, código NEC `0xFFC23D`) que ativa o sistema sem voz.

### Botões

| Botão | Pino | Ligação |
|---|---|---|
| BOOT (na placa) | GPIO0 | já vem na placa |
| S1 (externo) | GPIO5 | uma perna no GPIO5 e a outra no GND |

Os dois usam o resistor de pull-up interno (`INPUT_PULLUP`): solto = nível alto; apertado = nível baixo.

### LED RGB da placa

O LED RGB endereçável da DevKitC-1 fica no GPIO48. Em algumas placas ele está no GPIO38; ajuste `PINO_LED_RGB` em `firmware/controle_voz/src/config.h`. Use `-1` se a placa não tiver LED.

| Cor | Significado |
|---|---|
| verde | escutando: fale o comando |
| azul | enviando infravermelho |
| apagado | dormindo: diga "Controle" ou aperte o botão |

## Montagem e posicionamento

- O microfone deve ficar **perto do usuário e longe do alto-falante da TV**. O alcance do emissor com transistor permite deixar a placa longe da TV.
- Os LEDs precisam ter **linha de visada** para os sensores da TV e do receptor. Um objeto na frente do LED faz o MUTE se perder. O firmware detecta e avisa ("Confira o LED").
- Para uso final, a placa pode ser alimentada por um carregador USB comum, sem computador.

## Resumo dos pinos

| GPIO | Uso | Definido em |
|---|---|---|
| 0 | botão BOOT | `config.h` (`PINOS_BOTAO`) |
| 4 | KY-022 | `config.h` (`PINO_RECEPTOR_IR`) |
| 5 | botão externo | `config.h` (`PINOS_BOTAO`) |
| 18 | base do transistor dos LEDs IR | `config.h` (`PINO_LED_IR`) |
| 40 | INMP441 SD | `config.h` (`PINO_SD`) |
| 41 | INMP441 WS | `config.h` (`PINO_WS`) |
| 42 | INMP441 SCK | `config.h` (`PINO_SCK`) |
| 48 | LED RGB da placa | `config.h` (`PINO_LED_RGB`) |
