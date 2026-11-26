# `scripts/dados/coletar_dados.py`

Baixa o **Multilingual Spoken Words Corpus (MSWC)** em português, conta quantas gravações existem de cada palavra e separa os áudios das palavras candidatas em uma pasta por palavra.

O MSWC é formado por palavras recortadas automaticamente de frases do Common Voice (Mazumder et al., 2021). Licença CC-BY 4.0. Fonte: <https://huggingface.co/datasets/MLCommons/ml_spoken_words>.

## Requisitos

Só a biblioteca padrão do Python 3.8+ e acesso à internet.

## Uso

Na raiz do repositório:

```bash
# só as contagens (baixa apenas a tabela de divisões, que é pequena)
python scripts/dados/coletar_dados.py --so-contar

# contagens + extração dos áudios (baixa alguns GB na primeira vez)
python scripts/dados/coletar_dados.py
```

## Opções

| Opção | Padrão | Efeito |
|---|---|---|
| `--so-contar` | desligado | só gera as tabelas de contagem, sem baixar os áudios |
| `--max` | 1000 | máximo de áudios por palavra candidata |
| `--desconhecido` | 600 | quantos áudios de palavras aleatórias vão para a classe desconhecido |
| `--piso` | 150 | mínimo de gravações para a palavra ser marcada como "ok" na tabela |
| `--semente` | 42 | semente do sorteio |

## O que ele faz

1. **Tabela de divisões.** Baixa `splits.tar.gz` e lê os CSVs de treino, validação e teste. Cada áudio vira um registro com palavra, divisão, validade, locutor e gênero.
2. **Contagem.** Para cada palavra de `CANDIDATAS` e `PARECIDAS`, conta os áudios válidos, a divisão, os locutores distintos e o gênero. A situação é `AUSENTE` (0), `pouca` (abaixo de `--piso`) ou `ok`. A tabela é impressa na tela e salva em CSV.
3. **Escolha** (se não for `--so-contar`):
   - todas as candidatas, até `--max` cada uma, vão para a própria pasta;
   - as `PARECIDAS` (palavras que soam como comandos: "para", "mas", "mês", "lugar", "baixa", "muda", "volta", "ligado", "controlar", "volume", "canal"), até 40 cada, vão para `desconhecido`;
   - palavras aleatórias, até 2 de cada, vão para `desconhecido` até completar `--desconhecido`.
4. **Extração.** Baixa os pacotes de áudio de cada divisão, um por vez, e grava só os áudios escolhidos. Para quando todos foram encontrados.

As candidatas (`CANDIDATAS`) cobrem cada função com alternativas, para comparar quantas gravações reais cada opção tem:

| Função | Palavras |
|---|---|
| ativação | controle, televisão, atenção, sistema |
| energia | ligar, desligar, liga, desliga |
| volume + | aumentar, subir, aumenta, mais |
| volume − | diminuir, abaixar, diminui, abaixa, menos |
| canal + | próximo, seguinte, avançar, cima |
| canal − | anterior, voltar, baixo |
| mudo | silêncio, mudo, parar |
| entrada | mudar, entrada, trocar |
| confirmar | confirmar |

## Arquivos gerados

| Caminho | Conteúdo |
|---|---|
| `mswc_download/` | downloads (cache; um arquivo existente não é baixado de novo) |
| `dataset/<palavra>/<palavra>.<id>.wav` | áudios de cada candidata |
| `dataset/desconhecido/desconhecido.<palavra>_<id>.wav` | áudios da classe desconhecido |
| `contagem_candidatas.csv` | função, palavra, total, válidos, treino, dev, teste, locutores, masculino, feminino, situação |
| `contagem_todas_palavras.csv` | todas as palavras da base: total, válidos, locutores |

## O que a contagem mostrou

Clipes válidos no MSWC em português, contados em 08/10/2026:

| Palavra | Clipes |
|---|---|
| próximo | 83 |
| voltar | 79 |
| silêncio | 71 |
| mudar | 28 |
| ligar, aumentar | 26 |
| controle | 17 |
| desligar | 4 |
| diminuir, confirmar | 0 |

Nenhum comando passou do piso de 150 gravações. Por isso, os comandos foram completados com voz sintética ([`gerar_sintetico.py`](gerar_sintetico.md)) e com gravações feitas pelo microfone da placa ([`gravar.py`](gravar.md)). Para a classe Desconhecido, ao contrário, o MSWC tem milhares de palavras.

## Próximo passo

[`gerar_sintetico.py`](gerar_sintetico.md) lê a pasta `dataset/`.
