# `scripts/dados/gerar_sintetico.py`

Monta a pasta final de cada classe misturando as gravações reais do MSWC com **voz sintética em português do Brasil**, até completar o número de amostras desejado. Todo áudio sai com exatamente 1 s, 16 kHz, mono e 16 bits.

A voz sintética vem do serviço de leitura em voz alta da Microsoft, pela biblioteca [edge-tts](https://github.com/rany2/edge-tts), que é gratuita e dispensa conta, mas precisa de internet.

## Requisitos

```bash
pip install edge-tts numpy scipy soundfile
```

Antes, rode o [`coletar_dados.py`](coletar_dados.md) para criar a pasta `dataset/`.

## Uso

Na raiz do repositório:

```bash
# as 10 palavras do vocabulário + a classe Desconhecido
python scripts/dados/gerar_sintetico.py

# só algumas palavras, sem refazer o Desconhecido
python scripts/dados/gerar_sintetico.py --palavras mudar voltar --sem-desconhecido
```

## Opções

| Opção | Padrão | Efeito |
|---|---|---|
| `--palavras` | as 10 do vocabulário | palavras a gerar (com acento, como no MSWC: `próximo`, `silêncio`) |
| `--sem-desconhecido` | desligado | não refaz a classe Desconhecido |
| `--alvo` | 300 | total de áudios por comando (reais + sintéticos) |
| `--max-reais` | 200 | teto de áudios reais do MSWC por comando; o resto é sintético |
| `--desc-reais` | 300 | áudios reais do MSWC na classe Desconhecido |
| `--desc-tts` | 150 | áudios sintéticos na classe Desconhecido |
| `--origem` | `dataset` | pasta criada pelo `coletar_dados.py` |
| `--semente` | 42 | semente do sorteio |

## O que ele faz

Para cada palavra:

1. **Reais.** Copia até `min(--alvo, --max-reais)` áudios de `dataset/<palavra>/`, convertidos para 1 s, 16 kHz e mono (cortados ou completados com silêncio).
2. **Sintéticos.** Completa até `--alvo` com voz sintética:
   - sorteia combinações de voz (todas as vozes `pt-BR` disponíveis), velocidade (−15% a +20%), tom (−15 a +15 Hz) e pontuação final ("." ou "!");
   - baixa no máximo 80 falas por comando (`MAX_FALAS_POR_PALAVRA`) e guarda em `tts_cache/`, que é reaproveitado nas próximas execuções;
   - de cada fala baixada, gera variações locais até completar o total (`montar_um_segundo`).

Para a classe Desconhecido, faz o mesmo com `dataset/desconhecido/` e com a lista `DISTRATORES`: palavras parecidas com os comandos ("ligado", "volta", "próxima"...) e palavras comuns ("casa", "água", "obrigado"...). Sem essas falas sintéticas, o modelo poderia aprender que "voz sintética = comando".

### Variações aplicadas a cada fala (`montar_um_segundo`)

| Variação | Faixa |
|---|---|
| velocidade (reamostragem, que também muda o tom) | fator de 0,92 a 1,10 |
| corte do silêncio | margem de cerca de 30 ms antes e 50 ms depois; rampa de 5 ms nas bordas |
| palavra longa | acelera só o necessário para caber em 0,92 s; descarta se precisar de mais de 25% |
| fala curta demais (< 150 ms) | descartada |
| volume | pico de 0,25 a 0,9 |
| posição | início sorteado dentro do segundo |
| ruído de fundo | gaussiano, de −62 a −48 dB |

## Arquivos gerados

| Caminho | Conteúdo |
|---|---|
| `dataset_final/<Classe>/<Classe>.orig_NNNN.wav` | reais do MSWC |
| `dataset_final/<Classe>/<Classe>.tts_NNNN.wav` | sintéticos |
| `tts_cache/<palavra>/<voz>_v±V_t±T_<p\|e>.mp3` | falas baixadas |

O nome da classe é a palavra **sem acento e com inicial maiúscula** (`próximo` → `Proximo`), igual ao modelo e ao firmware. No Edge Impulse, suba as pastas com **"Infer from filename"**: o texto antes do primeiro ponto vira o rótulo.

As pastas das classes pedidas são **apagadas e refeitas** a cada execução; as outras ficam como estão.

## Composição usada no modelo final

| Classe | Composição |
|---|---|
| cada comando | 300 amostras: as reais do MSWC (de 0 a 83, conforme a palavra) + voz sintética |
| Desconhecido | cerca de 1.800: palavras reais do MSWC e cerca de 300 sintéticas |

Para chegar a esse tamanho do Desconhecido, é preciso mais palavras reais que o padrão. Por exemplo: `coletar_dados.py --desconhecido 1500` e `gerar_sintetico.py --desc-reais 1500 --desc-tts 300`. Os valores exatos usados nessa execução não foram registrados; os do exemplo chegam perto da composição descrita.

## Próximo passo

[`baixar_ruido.py`](baixar_ruido.md) monta a classe `_noise_`; [`misturar_ruido.py`](misturar_ruido.md) cria versões das palavras com o som da TV.
