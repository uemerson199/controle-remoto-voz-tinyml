# Modelo de reconhecimento

O modelo foi treinado no [Edge Impulse](https://edgeimpulse.com/) e exportado como biblioteca Arduino. A biblioteca fica em `firmware/controle_voz/lib/Keyword_inferencing/` e contém o pré-processamento MFCC, a rede quantizada e o código de inferência (TensorFlow Lite for Microcontrollers compilado pelo EON Compiler).

## Identificação

| Item | Valor |
|---|---|
| Projeto no Edge Impulse | "Keyword", ID 1133463 |
| Versão da exportação (deploy) | 4 (modelo final "v4") |
| Classes (12) | Aumentar, Confirmar, Controle, Desconhecido, Desligar, Diminuir, Ligar, Mudar, Proximo, Silencio, Voltar, `_noise_` |
| Entrada | 1 s de áudio, 16 kHz, mono (16.000 amostras) |

Na partida, o firmware imprime `MODELO projeto=1133463 versao_deploy=4` para confirmar qual modelo está na placa.

## Pré-processamento (bloco MFCC)

Valores lidos de `lib/Keyword_inferencing/src/model-parameters/model_variables.h`:

| Parâmetro | Valor |
|---|---|
| Comprimento do quadro | 0,02 s (20 ms) |
| Passo do quadro | 0,02 s |
| Coeficientes cepstrais | 13 |
| Filtros Mel | 32 |
| Tamanho da FFT | 256 |
| Pré-ênfase | 0,98 |
| Normalização pela média (janela) | 101 quadros |
| Frequência mínima / máxima | 0 / não definida (metade da taxa de amostragem) |

Resultado: **50 quadros × 13 coeficientes = 650 valores** por janela de 1 s.

## Arquitetura (DS-CNN)

Rede convolucional separável em profundidade, inspirada na DS-CNN de Zhang et al. (2017, "Hello Edge"), escrita no modo Expert do Edge Impulse:

```
entrada 650 ──► GaussianNoise(0,2) ──► Reshape (50, 13, 1)
  ──► Conv2D 64 filtros, núcleo 10×4, passo 2×2, padding same ──► BatchNorm ──► ReLU
  ──► 4 × [ DepthwiseConv2D 3×3 ──► BatchNorm ──► ReLU ──► Conv2D 64 filtros 1×1 ──► BatchNorm ──► ReLU ]
  ──► Dropout 0,25 ──► GlobalAveragePooling2D ──► Dense 12, softmax
```

A mesma arquitetura está implementada em `scripts/avaliacao/comparar_modelos.py` (função `construir`, chave `dscnn`), usada na comparação offline.

## Treino

| Item | Valor |
|---|---|
| Épocas | 100 |
| Otimizador | Adam, taxa de aprendizado 0,005 (β1 0,9; β2 0,999) |
| Lote | 32 |
| Aumento de dados | ruído gaussiano na entrada (0,2) e SpecAugment: 1 máscara de frequência de até 4 bandas, 1 máscara de tempo de 1 quadro, sem time warp |
| Pesos por classe | ligados (classes desbalanceadas) |
| Quantização | int8, por canal |
| Divisão treino/teste | automática do Edge Impulse, em torno de 80/20 |

O código do modo Expert fica no projeto do Edge Impulse e não está neste repositório.

## Desempenho

| Medida | Valor | Origem |
|---|---|---|
| Acurácia de validação (int8) | 96,4% | Edge Impulse, treino do v4 |
| RAM de pico (estimada) | 34,4 KB | Edge Impulse |
| Flash (estimada) | 70,4 KB | Edge Impulse |
| Tempo por janela no ESP32-S3 | MFCC 44 ms + rede 63 ms = 108 ms | medido pela placa (linha `TEMPO`) |

A acurácia de uma única divisão dos dados variou vários pontos entre treinos: com os mesmos dados e outro sorteio, a validação da DS-CNN foi de 90,8%. Por isso, a escolha entre modelos foi feita com testes na placa.

## Dados de treino

Resumo da composição (detalhes em [reproduzir.md](reproduzir.md)):

- **Comandos:** gravações reais do MSWC em português, completadas até 300 amostras por palavra com voz sintética (edge-tts).
- **Desconhecido:** cerca de 1.800 amostras, sendo palavras reais do MSWC (incluindo algumas parecidas com os comandos) e cerca de 300 de voz sintética.
- **`_noise_`:** ruído do conjunto de palavras-chave do Edge Impulse (MS-SNSD) e 300 s de áudio de TV gravados pelo próprio INMP441.
- **Gravações pela placa:** 30 de "diminuir" e 40 de "controle".
- **Misturas com o som da TV:** 120 por classe, com relação sinal-ruído de 0 a 15 dB.

## Trocar o modelo

1. No Edge Impulse, abra **Deployment**, escolha **Arduino library**, otimização **Quantized (int8)** e compilador **EON**, e clique em **Build**.
2. Descompacte o `.zip`. Ele cria uma pasta `<Projeto>_inferencing`.
3. Apague `firmware/controle_voz/lib/Keyword_inferencing` e coloque a pasta nova no lugar.
4. Se o nome mudar, ajuste o `#include <Keyword_inferencing.h>` no início de `src/main.cpp`.
5. Grave o firmware e confira na partida:
   - `MODELO ... versao_deploy=` mostra a versão nova;
   - `CLASSES` lista as classes com os nomes esperados;
   - `TEMPO por janela` fica abaixo de 125 ms. Se aparecer `** LENTO DEMAIS **`, o modelo não cabe no passo da janela deslizante.

### Nomes das classes

O firmware compara os nomes sem diferenciar maiúsculas e minúsculas, mas **sem acento**: as classes precisam se chamar `Proximo` e `Silencio`, e não `Próximo` e `Silêncio`. Além disso:

- toda classe que começa com `_` é tratada como ruído;
- `Desconhecido` (ou `noise`, `ruido`) não é comando;
- a palavra de ativação é a classe `Controle` (`PALAVRA_ATIVACAO` em `config.h`).

Os scripts `gerar_sintetico.py`, `baixar_ruido.py`, `misturar_ruido.py` e `gravar.py` já geram os arquivos com esses nomes.
