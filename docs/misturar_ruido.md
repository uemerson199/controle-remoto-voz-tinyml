# `scripts/dados/misturar_ruido.py`

Cria versões das palavras com o **som da TV por baixo**, em várias relações sinal-ruído (SNR). Sem esses exemplos, o modelo só tinha visto comandos limpos e classificava como ruído qualquer comando falado com a TV ligada.

## Requisitos

```bash
pip install numpy soundfile
```

Antes, é preciso ter:

- as palavras em `dataset_final/` ([`gerar_sintetico.py`](gerar_sintetico.md)) e/ou em `gravacoes/` ([`gravar.py`](gravar.md));
- pelo menos 20 arquivos de som de TV em `gravacoes/ruido_tv/`:

```bash
python scripts/gravacao/gravar.py --ruido 120 --label ruido_tv
```

## Uso

Na raiz do repositório:

```bash
# 120 misturas por classe, para todas as classes
python scripts/dados/misturar_ruido.py

# só "mudar", só a partir das gravações da placa, com outro prefixo
python scripts/dados/misturar_ruido.py --palavras mudar --so-gravacoes --prefixo mixrec
```

## Opções

| Opção | Padrão | Efeito |
|---|---|---|
| `--dados` | `dataset_final` | pasta com as palavras (`gerar_sintetico.py`) |
| `--gravacoes` | `gravacoes` | pasta com as gravações da placa (`gravar.py`) |
| `--ruido` | `<gravacoes>/ruido_tv` | pasta com o som da TV |
| `--por-classe` | 120 | misturas por classe |
| `--snr` | 0 3 6 10 15 | relações sinal-ruído sorteadas, em dB |
| `--palavras` | todas | só estas classes (com ou sem acento) |
| `--so-gravacoes` | desligado | usa só as gravações da placa como fonte |
| `--prefixo` | `mix` | prefixo dos arquivos gerados |
| `--semente` | 7 | semente do sorteio |

## O que ele faz

Para cada classe (Controle, Ligar, Desligar, Aumentar, Diminuir, Proximo, Voltar, Mudar, Silencio, Confirmar e Desconhecido):

1. Junta os WAV das pastas com o nome da classe em `--dados` e `--gravacoes`. O nome da pasta é comparado sem acento e sem maiúsculas, então `próximo/` e `Proximo/` valem.
2. Sorteia `--por-classe` arquivos; se houver menos, repete alguns.
3. Para cada arquivo:
   - lê a voz e um trecho de TV sorteado, ambos convertidos para 1 s, 16 kHz e mono;
   - mede o RMS **só dos quadros com fala** (quadros de 20 ms acima de 10% do mais forte), para a SNR refletir a palavra e não o silêncio em volta;
   - sorteia a SNR entre os valores de `--snr`, com ±1,5 dB de variação;
   - desloca a TV circularmente por um tempo sorteado e ajusta o volume dela para a SNR escolhida;
   - soma, normaliza o pico para 0,3 a 0,9 e acrescenta um ruído mínimo (desvio de 10⁻⁴).
4. Antes de gerar, apaga só os arquivos antigos com o mesmo prefixo naquela classe.

## Arquivos gerados

`dataset_ruidoso/<Classe>/<Classe>.<prefixo>_NNNN.wav` (1 s, 16 kHz, mono, 16 bits).

No Edge Impulse, suba com **"Infer from filename"**: o rótulo será o nome da classe.

## Cuidados

- As misturas são **cópias de amostras que já estão no treino**, com outro fundo. Se uma mistura cair no teste e a amostra original no treino, a acurácia do Edge Impulse fica otimista. A medida que vale é o teste na placa.
- Use para os testes um som de TV **diferente** do usado aqui, para não medir o sistema com o mesmo áudio do treino.
- **Atalho de domínio.** Misturar gravações da placa em só uma classe faz o modelo associar "som do microfone da placa" àquela classe. No TCC, isso aconteceu com "Mudar": o modelo v6 chegou a 93,0% na validação, mas acertou só 34 de 50 na placa, e 6 das 8 trocas foram para "Mudar". Mantenha as gravações da placa em proporção semelhante em todas as classes.
