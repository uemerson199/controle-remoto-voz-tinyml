# `scripts/dados/baixar_ruido.py`

Monta a classe de ruído (`_noise_`) com ruído real de uma base pública: a classe "noise" do conjunto de palavras-chave do Edge Impulse. Esse ruído vem do Microsoft Scalable Noisy Speech Dataset (MS-SNSD; Reddy et al., 2019): ar-condicionado, digitação, rua, conversa ao fundo e outros. Ruído não tem idioma, então serve igual para o português.

## Requisitos

```bash
pip install numpy soundfile
```

## Uso

Na raiz do repositório:

```bash
python scripts/dados/baixar_ruido.py
python scripts/dados/baixar_ruido.py --quantidade 500
```

## Opções

| Opção | Padrão | Efeito |
|---|---|---|
| `--quantidade` | 300 | máximo de áudios de 1 s |
| `--semente` | 42 | semente do sorteio |

## O que ele faz

1. Baixa o pacote `Audio Classification - Keyword Spotting.zip` do Edge Impulse (uma vez só; fica em `ruido_download/`).
2. Acha os áudios de ruído pelo `info.labels` do pacote e também pelo nome do arquivo ou da pasta (`noise`).
3. Lê cada áudio com o soundfile. Se ele recusar, usa um leitor de WAV próprio (PCM de 8, 16, 24 ou 32 bits e float de 32 bits) e, por último, o formato JSON do Edge Impulse.
4. Converte para 16 kHz, se preciso, e corta em pedaços de 1 s. Pedaços com menos de 0,5 s são descartados; um pedaço final entre 0,5 e 1 s é completado repetindo o próprio áudio.
5. Para ao atingir `--quantidade`.

Se nada puder ser lido, imprime um diagnóstico com as extensões encontradas e os primeiros erros.

## Arquivos gerados

| Caminho | Conteúdo |
|---|---|
| `ruido_download/keyword_spotting.zip` | pacote baixado (cache) |
| `dataset_final/_noise_/_noise_.NNNN.wav` | áudios de 1 s, 16 kHz, mono, 16 bits |

No Edge Impulse, suba a pasta com **"Infer from filename"**: o rótulo será `_noise_`. O firmware trata toda classe que começa com `_` como ruído: ela não pontua na regra de decisão e é a única que atualiza a estimativa do som de fundo.

## Ruído da TV

O ruído desta base não tem som de televisão. No modelo final, a classe `_noise_` também recebeu 300 s de áudio de TV gravados pela própria placa com o [`gravar.py`](gravar.md):

```bash
python scripts/gravacao/gravar.py --ruido 120 --label ruido_tv
```

Suba a pasta `gravacoes/ruido_tv` com o rótulo `_noise_` escolhido manualmente no Edge Impulse.
