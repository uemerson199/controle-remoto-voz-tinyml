# Firmware `gravador_voz`

```
firmware/gravador_voz/
├── platformio.ini      ESP32-S3 N16R8, serial a 921.600 baud
└── src/main.cpp        captura, detecção de fala e envio em base64
```

Transforma a placa em um gravador: o áudio é captado pelo INMP441 e enviado pela serial ao computador, onde o script [`gravar.py`](gravar.md) salva os arquivos WAV.

As gravações saem **com o mesmo microfone, o mesmo ganho e a mesma regra de detecção de fala** do controle. Por isso, representam o que o modelo vai ouvir no uso real, o que voz sintética e gravações públicas não fazem.

## Compilar e gravar

1. Abra `firmware/gravador_voz` no VS Code com o PlatformIO.
2. Clique em **Upload**.
3. **Feche o monitor serial**: o `gravar.py` precisa da porta só para ele.

A serial trabalha a **921.600 baud**, para o áudio passar depressa.

## Protocolo pela serial

O computador manda comandos de texto terminados em `\n`:

| Comando | Resposta |
|---|---|
| `P` | `@@PRONTO` |
| `G` | espera uma fala por até 6 s e manda 1 s de áudio com a fala dentro; ou `@@TIMEOUT` |
| `R <segundos>` | grava de 1 a 60 s de áudio contínuo e manda |
| outro | `@@ERRO comando desconhecido` |

Cada envio de áudio tem este formato:

```
@@AUDIO <n_amostras> pico=<pico> fundo=<fundo> duracao=<ms>
@@D <até 768 bytes em base64>
@@D ...
@@FIM
```

As amostras são inteiros de 16 bits com sinal, little-endian, a 16 kHz.

Na partida, a placa manda `@@PRONTO`. Se o microfone não iniciar, manda `@@ERRO microfone (I2S) nao iniciou`.

## Como uma fala é recortada (`G`)

1. A janela de 1 s avança 125 ms por vez, como no controle.
2. O nível de fundo é acompanhado continuamente, inclusive enquanto a placa espera comandos.
3. Quando a fala fica **inteira** na janela (mesma regra do controle: pico ≥ 1,5 × fundo, 20 ms de silêncio antes, 100 ms depois, duração ≥ 120 ms), a placa espera mais 2 passos (250 ms, `PASSOS_DE_ESPERA`). Assim, a palavra fica mais perto do meio da janela.
4. A placa manda a janela de 1 s.
5. Depois do envio, descarta o áudio acumulado enquanto transmitia.

O cabeçalho informa o pico e a duração medida da fala. O `gravar.py` usa o pico para avisar quando a gravação saturou.

## Gravação contínua (`R`)

- Usa a PSRAM para guardar até 60 s de áudio; se não houver memória, responde `@@ERRO sem memoria ...`.
- O `gravar.py` pede blocos de no máximo 30 s e fatia o resultado em arquivos de 1 s.

## Ajustes

| Constante | Valor | Observação |
|---|---|---|
| `GANHO_BITS` | 13 | igual ao do controle |
| `FATOR_SOBRE_FUNDO`, `CORTE_PERCENTUAL`, `CORTE_SOBRE_FUNDO` | 1,5 / 20 / 1,5 | iguais aos do controle |
| `SILENCIO_ANTES_MS`, `SILENCIO_DEPOIS_MS`, `DURACAO_MINIMA_MS` | 20 / 100 / 120 | iguais aos do controle |
| `PASSOS_DE_ESPERA` | 2 | passos de 125 ms entre detectar a fala e recortar |
| `TEMPO_PARA_FALAR_MS` | 6000 | prazo do comando `G` |

Se mudar os ajustes de detecção no `controle_voz`, mude aqui também, para as gravações continuarem representando o uso real.

A estimativa de fundo do gravador é um pouco diferente da do controle: aqui ela é atualizada em toda janela (peso 0,05 quando o pico é menor que 1,5 × o fundo, 0,005 caso contrário), porque não há modelo para dizer quais janelas são ruído.

## Ligações

As mesmas do controle para o INMP441 (veja [hardware.md](hardware.md)): SCK no GPIO42, WS no GPIO41 e SD no GPIO40. Os LEDs e o KY-022 podem continuar ligados; o gravador não os usa.

## Testar sem o script

Dá para conversar com o gravador pelo monitor do PlatformIO, a 921.600 baud:

```bash
pio device monitor -b 921600
```

Digite `P` e Enter: a resposta deve ser `@@PRONTO`. Com `G`, fale uma palavra: aparecem `@@AUDIO ...`, várias linhas `@@D ...` e `@@FIM`. O áudio em base64 não é legível; para salvar, use o [`gravar.py`](gravar.md).

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `@@ERRO microfone (I2S) nao iniciou` | fiação ou alimentação do INMP441 | conferir SCK, WS, SD, VDD em 3V3 e L/R no GND |
| sempre `@@TIMEOUT` | fala baixa ou fundo alto | falar mais perto; conferir se o `fundo` do cabeçalho não está alto |
| `pico=32767` nos cabeçalhos | saturação | falar mais longe ou usar `GANHO_BITS = 14` (e o mesmo no controle) |
| `@@ERRO sem memoria` | pedido de muitos segundos sem PSRAM | pedir menos segundos (o `gravar.py` já pede blocos de 30 s) |
| monitor com caracteres estranhos | velocidade errada | usar 921.600 baud |
