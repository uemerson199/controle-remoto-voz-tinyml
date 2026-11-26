# Reproduzir o projeto do zero

Este guia segue a ordem em que o sistema foi construído. Todos os comandos Python são executados **na raiz do repositório**, com o ambiente virtual ativo:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r scripts/requirements.txt
```

As pastas de dados criadas pelos scripts (`dataset/`, `dataset_final/`, `gravacoes/` etc.) ficam na raiz e já estão no `.gitignore`.

---

## 1. Montar o hardware

Siga [hardware.md](hardware.md).

## 2. Capturar os códigos infravermelhos

1. Grave o firmware [`captura_ir`](captura_ir.md) e aperte os botões dos controles originais.
2. Teste os códigos com o [`envio_ir`](envio_ir.md), inclusive códigos discretos de ligar e desligar, se existirem.
3. Coloque os códigos em `firmware/controle_voz/src/codigos_ir.h` (veja [controle_voz.md](controle_voz.md#códigos-infravermelhos)).

## 3. Montar o conjunto de dados

### 3.1 Gravações públicas (MSWC)

```bash
python scripts/dados/coletar_dados.py --so-contar   # confira quantas gravações cada palavra tem
python scripts/dados/coletar_dados.py               # extrai os áudios para dataset/
```

Detalhes em [coletar_dados.md](coletar_dados.md).

### 3.2 Voz sintética

```bash
python scripts/dados/gerar_sintetico.py
```

Cria `dataset_final/<Classe>/` com 300 amostras por comando e a classe Desconhecido. Detalhes em [gerar_sintetico.md](gerar_sintetico.md).

### 3.3 Ruído

```bash
python scripts/dados/baixar_ruido.py
```

Cria `dataset_final/_noise_/` com ruído do MS-SNSD ([baixar_ruido.md](baixar_ruido.md)).

### 3.4 Gravações pela placa

Grave o firmware [`gravador_voz`](gravador_voz.md), feche o monitor serial e rode [`gravar.py`](gravar.md):

```bash
# som da TV: duas rodadas em volume alto e uma em volume normal (cerca de 300 s no total)
python scripts/gravacao/gravar.py --ruido 120 --label ruido_tv
python scripts/gravacao/gravar.py --ruido 120 --label ruido_tv
python scripts/gravacao/gravar.py --ruido 60 --label ruido_tv

# palavras com pouca voz real
python scripts/gravacao/gravar.py --palavras diminuir --repeticoes 30
python scripts/gravacao/gravar.py --palavras controle --repeticoes 40
```

No modelo final, entraram 30 gravações de "diminuir" e 40 de "controle", todas da voz do autor.

Para um modelo melhor, grave **todas** as palavras, com **vários locutores** e em **proporção semelhante** entre as classes; gravar só algumas classes cria atalho de domínio (veja [misturar_ruido.md](misturar_ruido.md#cuidados)).

### 3.5 Palavras com o som da TV

```bash
python scripts/dados/misturar_ruido.py
```

Cria `dataset_ruidoso/<Classe>/` com 120 misturas por classe, com SNR de 0 a 15 dB ([misturar_ruido.md](misturar_ruido.md)).

### Resumo do que subir no Edge Impulse

| Pasta | Rótulo |
|---|---|
| `dataset_final/<Classe>/` | "Infer from filename" |
| `dataset_final/_noise_/` | "Infer from filename" (`_noise_`) |
| `gravacoes/<Classe>/` | "Infer from filename" |
| `gravacoes/ruido_tv/` | escolher `_noise_` manualmente |
| `dataset_ruidoso/<Classe>/` | "Infer from filename" |

Em **Data acquisition → Upload data**, deixe a divisão treino/teste automática (em torno de 80/20).

Confira em **Data acquisition** se aparecem exatamente as 12 classes: Aumentar, Confirmar, Controle, Desconhecido, Desligar, Diminuir, Ligar, Mudar, Proximo, Silencio, Voltar e `_noise_`. Um rótulo com grafia diferente (acento, espaço, maiúscula) cria uma classe a mais.

## 4. Treinar o modelo no Edge Impulse

1. **Create impulse:**
   - Time series data: janela de 1.000 ms, 16 kHz;
   - Processing block: **Audio (MFCC)**;
   - Learning block: **Classification**.
2. **MFCC:** use os parâmetros de [modelo.md](modelo.md#pré-processamento-bloco-mfcc) e clique em **Generate features**.
3. **Classifier:** mude para **Expert mode** e escreva a DS-CNN descrita em [modelo.md](modelo.md#arquitetura-ds-cnn), com 100 épocas, taxa de aprendizado 0,005 e lote 32.
4. Treine e confira a matriz de confusão (int8). Em **Model testing**, avalie o conjunto de teste.

A acurácia de uma única divisão dos dados varia vários pontos entre treinos. Confirme a escolha com testes na placa (passo 7).

## 5. Exportar a biblioteca

**Deployment → Arduino library**, com **Quantized (int8)** e o **EON Compiler**. Coloque a pasta descompactada em `firmware/controle_voz/lib/` (veja [modelo.md](modelo.md#trocar-o-modelo)).

## 6. Gravar o firmware do controle

Abra `firmware/controle_voz` no PlatformIO e clique em **Upload**. No monitor:

- `TEMPO por janela` deve ficar abaixo de 125 ms;
- `CLASSES` deve listar as 12 classes.

## 7. Avaliar

### 7.1 Acerto com voz real

```bash
python scripts/avaliacao/relatorio.py
# cenário: "silencio 1m"; tipo 1; 5 repetições (50 tentativas)
```

Faça várias baterias, de preferência com locutores que não gravaram dados de treino ([relatorio.md](relatorio.md)).

### 7.2 Acionamentos indevidos

```bash
python scripts/avaliacao/relatorio.py
# cenário: "tv ligada telejornal"; tipo 2; não fale e não anote nada por 20 a 30 min
```

### 7.3 Comparação de arquiteturas

Baixe as características MFCC do Edge Impulse para `features/` e rode:

```bash
python scripts/avaliacao/comparar_modelos.py
```

Detalhes em [comparar_modelos.md](comparar_modelos.md). Para medir o tempo de outra arquitetura **na placa**, treine-a no Edge Impulse, exporte a biblioteca, grave o `controle_voz` com ela e leia a linha `TEMPO`.
