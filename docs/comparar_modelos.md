# `scripts/avaliacao/comparar_modelos.py`

Compara **sete classificadores** sobre exatamente as mesmas características MFCC exportadas do Edge Impulse, com a mesma receita de treino e várias sementes aleatórias. A acurácia é medida depois da quantização para **int8**, o formato que roda no microcontrolador.

Modelos comparados:

| Chave | Modelo |
|---|---|
| `knn` | KNN, com k escolhido na validação |
| `dnn` | rede densa, 3 camadas de 128 |
| `cnn1d_8_16` | CNN 1D com 8 e 16 filtros (modelo v2 do projeto) |
| `cnn1d_16_32` | CNN 1D com 16 e 32 filtros (modelo v3) |
| `lstm` | LSTM de 64 unidades |
| `gru` | GRU de 64 unidades |
| `dscnn` | DS-CNN de 64 filtros (arquitetura do modelo final v4) |

## Requisitos

```bash
pip install tensorflow tf_keras scikit-learn numpy
```

O `tf_keras` (Keras 2) é recomendado. Com Keras 3, a conversão para TFLite int8 pode falhar ou travar. Se ele estiver instalado, o script usa sozinho `TF_USE_LEGACY_KERAS=1`.

## Entrada: características do Edge Impulse

No Edge Impulse, abra **Dashboard → Download block output** e baixe a saída do bloco MFCC para treino e teste. Coloque os quatro arquivos `.npy` em `features/`, na raiz do repositório:

```
features/
├── ei-keyword-mfcc-X_training.6.npy   (N_treino, 650) float32
├── ei-keyword-mfcc-y_training.6.npy   (N_treino, 4)   int64
├── ei-keyword-mfcc-X_testing.6.npy
└── ei-keyword-mfcc-y_testing.6.npy
```

O script procura pelos padrões `*X_training*.npy`, `*y_training*.npy`, `*X_testing*.npy` e `*y_testing*.npy`. Em `y`, o Edge Impulse grava várias colunas; o script usa a que tem entre 2 e 64 valores distintos (o rótulo, numerado a partir de 1). Com 12 classes, usa os nomes do projeto. Na partida, mostra quantas amostras há por classe, para conferir com o Edge Impulse.

## Uso

```bash
# tudo, com 3 sementes (pode levar horas)
python scripts/avaliacao/comparar_modelos.py

# conferência rápida, com uma semente
python scripts/avaliacao/comparar_modelos.py --sementes 1

# só alguns modelos
python scripts/avaliacao/comparar_modelos.py --modelos knn lstm dscnn
```

## Opções

| Opção | Padrão | Efeito |
|---|---|---|
| `--features` | `features` | pasta com os `.npy` |
| `--saida` | `resultados_comparacao` | pasta dos resultados |
| `--modelos` | todos | chaves da tabela acima |
| `--sementes` | 3 | treinos por rede, com sementes 100, 101, 102... |
| `--epocas` | 150 | máximo de épocas (com parada antecipada) |

## Procedimento

1. **Validação separada do treino.** 20% do treino, estratificado por classe (`random_state=42`), vira validação. Ela é usada para parada antecipada e para escolher o k do KNN. **O conjunto de teste não é usado para nenhuma escolha.**
2. **Receita comum** para todas as redes:
   - ruído gaussiano de 0,2 na entrada;
   - Adam com taxa 0,003 e `clipnorm` de 1,0;
   - lote de 32 e pesos por classe balanceados;
   - `EarlyStopping` pela acurácia de validação, com paciência de 20 e restauração dos melhores pesos;
   - `ReduceLROnPlateau` pela perda de validação (fator 0,5, paciência de 8, mínimo de 10⁻⁵).
3. **Quantização.** Cada rede é convertida para TFLite **int8 completo** (pesos, ativações, entrada e saída), com 300 exemplos de treino como dados representativos. Se não der certo, tenta com os pesos congelados como constantes; por último, aceita a quantização mista (parte em float), e o relatório informa isso.
4. **Avaliação.** O modelo TFLite roda amostra por amostra no conjunto de teste, e o script calcula:
   - acurácia float32 e int8;
   - F1 macro;
   - acerto (recall) por classe.
5. **KNN.** É padronizado, usa pesos por distância e escolhe k entre 1, 3, 5, 7, 9 e 15 pela validação; depois, é refeito com treino e validação juntos. O "tamanho" é o de guardar todos os exemplos (1 byte por valor), e os "MACs" são as comparações com todos eles.
6. **MACs** das redes: contagem aproximada das multiplicações-acumulações por janela nas camadas densas, convolucionais e recorrentes.

Os resultados são salvos depois de cada modelo; uma interrupção não perde o que já foi feito.

## Saída

| Arquivo | Conteúdo |
|---|---|
| `tabela.md` | por modelo: parâmetros, tamanho int8 (KB), MACs, acurácia float32 e int8, F1 macro e recall de "Mudar" (média ± desvio entre sementes); operações TFLite de cada modelo |
| `por_classe.md` | recall int8 por classe e modelo |
| `resultados.json` | todos os valores, por semente |

## Resultado no TCC

5.725 janelas de treino e 1.437 de teste, 12 classes, 3 sementes:

| Modelo | Tamanho int8 (KB) | Acurácia int8 (%) | F1 macro (%) | Ruído (%) | Desconhecido (%) |
|---|---|---|---|---|---|
| DS-CNN 64 | 46 | **91,5 ± 0,2** | 91,8 | 92,8 | 90,7 |
| LSTM 64 | 257 | 88,6 | 89,1 | 91,2 | 87,5 |
| GRU 64 | 533 | 88,0 | 88,4 | 85,1 | 86,9 |
| CNN 1D 16/32 | 16 | 84,7 | 86,0 | 86,0 | 68,9 |
| DNN 3×128 | 128 | 82,7 | 82,6 | 75,2 | 82,8 |
| KNN (k = 5) | ~3.600 | 80,9 | 79,8 | 10,7 | 88,2 |
| CNN 1D 8/16 | 11 | 79,1 | 80,9 | 86,5 | 57,7 |

Principais leituras:

- **Quantização.** A conversão para int8 custou no máximo 0,4 ponto percentual em todas as redes.
- **KNN.** Apesar de 80,9% de acurácia, reconheceu só 10,7% do ruído: na prática, tomaria quase todo ruído por comando.
- **CNN 1D pequenas.** Falharam na classe Desconhecido.
- **MACs e tempo.** O número de MACs **não previu o tempo** na placa: a LSTM faz cerca de 3,8 vezes menos MACs que a DS-CNN, mas levou 190 ms contra 63 ms no ESP32-S3. O tempo precisa ser medido no dispositivo (linha `TEMPO` do firmware).

## Limitações

- Uma única divisão treino/teste, a do Edge Impulse.
- O conjunto de teste contém voz sintética e misturas, e tende a superestimar o desempenho com voz real.
- A receita é a mesma para todos os modelos: justa, mas sem ajuste fino por arquitetura.
- A equivalência entre a acurácia int8 no computador e na placa se apoia na especificação comum de quantização do TensorFlow Lite e do TensorFlow Lite for Microcontrollers. Ela não foi verificada amostra a amostra.
- A DS-CNN daqui tem a mesma **arquitetura** do modelo final, mas não é o mesmo modelo: a receita de treino é outra (sem SpecAugment, com parada antecipada).
