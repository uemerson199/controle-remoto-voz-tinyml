# `scripts/gravacao/gravar.py`

Grava palavras e som de fundo **pelo microfone da própria placa**, usando o firmware [`gravador_voz`](gravador_voz.md). Gravações feitas assim têm o mesmo microfone, ganho e sala do uso real.

## Requisitos

```bash
pip install pyserial
```

1. Grave o firmware `gravador_voz` na placa.
2. **Feche o monitor serial do PlatformIO**: só um programa pode usar a porta por vez.
3. No Linux, o usuário precisa estar no grupo `dialout`, ou use `sudo chmod a+rw /dev/ttyUSB0`.

## Uso

Na raiz do repositório:

```bash
# as 10 palavras, 30 vezes cada
python scripts/gravacao/gravar.py

# só algumas palavras, 40 vezes cada
python scripts/gravacao/gravar.py --palavras diminuir controle --repeticoes 40

# 2 minutos de som de TV, sem falar nada
python scripts/gravacao/gravar.py --ruido 120 --label ruido_tv
```

## Opções

| Opção | Padrão | Efeito |
|---|---|---|
| `--porta` | a primeira `/dev/ttyUSB*` ou `/dev/ttyACM*` | porta da placa |
| `--palavras` | as 10 do vocabulário | palavras a gravar |
| `--repeticoes` | 30 | gravações por palavra |
| `--ruido SEGUNDOS` | 0 | em vez de palavras, grava este tempo de som contínuo |
| `--label` | `ruido_tv` | nome da pasta usada com `--ruido` |
| `--saida` | `gravacoes` | pasta de saída |

## Gravando palavras

O script mostra `Fale: LIGAR (1/30)`. Fale a palavra **uma vez**, em volume normal. A placa detecta quando a fala termina e manda 1 s com a palavra dentro. Resultados possíveis:

| Mensagem | Significado |
|---|---|
| `-> ok (pico 3200, 480 ms)` | gravado; pico e duração medidos pela placa |
| `ATENCAO: saturou, fale mais longe` | pico ≥ 32.000; o áudio foi gravado, mas cortado |
| `-> nao captou (timeout); de novo` | nenhuma fala completa em 6 s; o pedido se repete |

Depois de 5 falhas seguidas, o script sugere falar mais perto ou mais alto. Ctrl+C interrompe e mantém o que já foi gravado.

## Gravando som de fundo

Com `--ruido`, o script pede blocos de até 30 s e fatia cada um em arquivos de 1 s. Não fale durante a gravação.

## Arquivos gerados

| Modo | Caminho |
|---|---|
| palavras | `gravacoes/<Classe>/<Classe>.rec_<MMDD_HHMMSS>_NNN.wav` (ex.: `gravacoes/Proximo/Proximo.rec_1011_153012_000.wav`) |
| som de fundo | `gravacoes/<label>/<label>.rec_<MMDD_HHMMSS>_NNNN.wav` |

Todos com 1 s, 16 kHz, mono e 16 bits. O nome da classe sai sem acento e com inicial maiúscula, igual ao modelo.

## No Edge Impulse

- **Palavras:** suba `gravacoes/<Classe>` com "Infer from filename".
- **Som de TV:** suba `gravacoes/ruido_tv` escolhendo manualmente o rótulo `_noise_`.

O som de TV também é a entrada do [`misturar_ruido.py`](misturar_ruido.md).

## Boas práticas

- **Mesma posição do uso real.** Grave a cerca de 1 m da placa, na sala onde o controle vai ficar.
- **Volume natural.** Fale como falaria com o controle; o cabeçalho mostra o pico, e algo entre 2.000 e 6.000 é o típico da voz a 1 m.
- **Variedade.** Alterne entonação e ritmo entre as repetições e, se possível, grave várias pessoas.
- **Equilíbrio entre classes.** Gravar só algumas palavras pela placa ensina o modelo a associar "microfone da placa" a essas palavras (atalho de domínio; veja [misturar_ruido.md](misturar_ruido.md#cuidados)). Grave todas na mesma proporção.
- **Som de TV.** Grave em volumes diferentes (baixo, normal e alto) e com programas variados (telejornal, novela, música).

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `Nao achei a placa` | cabo, porta ou permissão | conferir o cabo; usar `--porta`; entrar no grupo `dialout` |
| `could not open port` / porta ocupada | monitor serial aberto | fechar o monitor do PlatformIO |
| `A placa nao respondeu` | firmware errado na placa | gravar o `gravador_voz` |
| `nao captou (timeout)` repetido | fala baixa ou fundo alto | falar mais perto e mais alto; reduzir o barulho |
| `ATENCAO: saturou` | fala alta ou perto demais | afastar-se da placa |

## Protocolo

Detalhado em [gravador_voz.md](gravador_voz.md). Em resumo:

- o script manda `P` até receber `@@PRONTO`;
- depois manda `G` (uma palavra) ou `R <segundos>` (som contínuo);
- recebe o áudio em base64 entre `@@AUDIO` e `@@FIM` e confere se o número de bytes bate com o anunciado.
