# Firmware `controle_voz`

Firmware final do controle remoto (versão v14.7). Escuta o microfone o tempo todo, reconhece os comandos com o modelo da biblioteca `Keyword_inferencing` e envia os códigos infravermelhos.

```
firmware/controle_voz/
├── platformio.ini
├── lib/Keyword_inferencing/     biblioteca exportada pelo Edge Impulse (modelo v4)
└── src/
    ├── main.cpp                 lógica do controle
    ├── config.h                 pinos e todos os ajustes
    └── codigos_ir.h             códigos infravermelhos da TV e do receptor
```

## Compilar e gravar

1. Abra `firmware/controle_voz` no VS Code com o PlatformIO.
2. Confira se `lib/Keyword_inferencing` existe (veja [modelo.md](modelo.md)).
3. Clique em **Upload**. O PlatformIO baixa sozinho a IRremoteESP8266.
4. Abra o **Monitor** (115.200 baud).

No `platformio.ini`:

- `lib_compat_mode = off` e `lib_ldf_mode = deep+` fazem o PlatformIO aceitar a biblioteca do Edge Impulse;
- as opções `board_*` configuram a memória da versão N16R8;
- se o monitor ficar vazio com o cabo na porta USB nativa (e não na porta UART), descomente `-DARDUINO_USB_CDC_ON_BOOT=1`.

No Linux, a porta serial (`/dev/ttyUSB0` ou `/dev/ttyACM0`) exige que o usuário esteja no grupo `dialout`.

## O que aparece na partida

```
Controle por voz com infravermelho
Modelo: 12 classes, janela de 1000 ms, 16000 Hz
MODELO projeto=1133463 versao_deploy=4
CLASSES Aumentar Confirmar Controle Desconhecido Desligar Diminuir Ligar Mudar Proximo Silencio Voltar _noise_
CONFIG firmware=v14.7 limiar=0.50 pontos_min=0.85 ...
TEMPO por janela: mfcc 44 ms + rede 63 ms = 108 ms (orcamento: 125 ms)
Pronto. Fale um comando.
```

- **`CONFIG`** lista os ajustes em vigor, para que cada relatório de teste registre a configuração usada.
- **`TEMPO`** é a média de 5 inferências feitas na partida. Se passar de 125 ms, aparece `** LENTO DEMAIS **`: o processamento não acompanharia o áudio.

## Funcionamento passo a passo

### 1. Captura do áudio

- O INMP441 é lido pelo driver I2S a 16 kHz, em quadros de 32 bits, canal esquerdo.
- O driver guarda o áudio em 16 buffers de DMA de 512 amostras, cerca de **0,5 s**. Isso absorve atrasos curtos, como o envio de um código infravermelho.
- Cada amostra de 24 bits é deslocada `GANHO_BITS = 13` bits para a direita (ganho de 8× em relação a 16 bits) e limitada a ±32.767.
- Os 2 primeiros segundos são descartados, porque o microfone demora a estabilizar.

### 2. Janela deslizante

A cada volta do `loop()`:

1. a janela de 1 s (16.000 amostras) descarta os 125 ms mais antigos e recebe 125 ms novos (`PASSO = N / 8`);
2. o classificador roda sobre a janela inteira (MFCC + DS-CNN, cerca de 108 ms);
3. o firmware escolhe a classe mais provável e calcula o **pico** da janela (maior amplitude absoluta).

O passo de 125 ms foi escolhido por dois motivos:

- **Tempo.** A cada 125 ms chegam 125 ms de áudio novo, e a análise precisa terminar antes disso. Se demorar mais, o atraso cresce a cada janela até o buffer encher e o áudio se perder. A LSTM, com 235 ms por janela, encheria o buffer em cerca de 1 s.
- **Regra de decisão.** Uma palavra típica, de cerca de 500 ms, fica inteira na janela durante cerca de 380 ms do deslocamento. Com passo de 125 ms, isso dá 3 ou 4 janelas para a regra de decisão; com 250 ms, no máximo 2.

### 3. Nível de fundo

A variável `fundo` estima o som ambiente:

- começa com o pico da primeira janela;
- só é atualizada nas janelas que o modelo classifica como ruído (classe que começa com `_`);
- acompanha depressa (peso 0,02) quando o pico é menor que 3 vezes o fundo, e devagar (peso 0,005) quando é bem maior;
- logo depois de emudecer a TV, cai depressa (peso 0,3) por 2,5 s.

O nível é expresso em unidades da amostra de 16 bits (0 a 32.767). Não é uma medida calibrada de pressão sonora, mas permite comparar os cenários. Referências observadas: silêncio, cerca de 200 a 400; TV em volume normal, alguns milhares.

### 4. Teste de fala inteira

O modelo foi treinado só com palavras inteiras. Com um pedaço de palavra (o começo dela entrando na janela, por exemplo), ele responde qualquer classe, muitas vezes com confiança alta. Por isso, uma janela só conta se a palavra estiver **inteira** dentro dela:

1. a janela precisa ser alta o bastante: pico ≥ `FATOR_SOBRE_FUNDO` (1,5) × fundo;
2. a janela é dividida em 50 quadros de 20 ms;
3. um quadro "tem som" se o pico dele passa do maior entre 20% do pico da janela (`CORTE_PERCENTUAL`) e 1,5 × o fundo (`CORTE_SOBRE_FUNDO`);
4. a fala vai do primeiro ao último quadro com som, e é considerada inteira se:
   - há pelo menos **20 ms** de silêncio antes (`SILENCIO_ANTES_MS`), ou seja, a palavra não está saindo pela esquerda;
   - há pelo menos **100 ms** de silêncio depois (`SILENCIO_DEPOIS_MS`), ou seja, a palavra já terminou;
   - a fala dura pelo menos **120 ms** (`DURACAO_MINIMA_MS`), o que descarta estalos.

### 5. Regra de decisão (fala inteira)

Enquanto a fala acontece:

1. em cada janela inteira, se a confiança da classe vencedora for ≥ `LIMIAR` (0,50) e ela não for ruído, a confiança é somada aos **pontos** daquela classe;
2. o firmware acompanha a fala até o fim: ela termina com 2 janelas seguidas sem fala inteira (`JANELAS_FORA`) ou com 7 janelas no total (`JANELAS_MAXIMO`);
3. um **comando é claro** quando:
   - o comando com mais pontos tem pelo menos `PONTOS_MINIMOS` (0,85);
   - e tem mais pontos que a classe Desconhecido;
4. o comando é executado assim que houver 3 janelas inteiras (`JANELAS_DECISAO`) com um comando claro, ou quando a fala termina;
5. se a fala termina sem comando claro, ela é **descartada**.

Depois de uma decisão, tudo é ignorado por 1,2 s (`PAUSA_MS`), para a mesma fala não ser executada duas vezes. Depois de um descarte, a pausa é de 250 ms (`PAUSA_DESCARTE_MS`).

| Parte da regra | Protege contra |
|---|---|
| Só janelas com a fala inteira | respostas do modelo a pedaços de palavra |
| Soma de até 3 janelas | uma janela isolada com resposta errada |
| Comparação com Desconhecido | executar um comando fraco quando a maioria das janelas diz "não é comando" |
| Mínimo de 0,85 ponto | decisões com pouca evidência |
| Fala acima do fundo | "comandos" vindos do som de fundo no mesmo volume dele |
| Pausa depois de decidir | executar duas vezes a mesma fala |

### 6. Modo ruidoso

Com o fundo alto (≥ `FUNDO_RUIDOSO` = 2.000), não há silêncio em volta da palavra e o teste de fala inteira deixa de funcionar. Nesse caso, também decide:

- a mesma classe de comando em **2 janelas seguidas** (`JANELAS_RUIDOSO`);
- com confiança ≥ 0,85 em cada uma (`CONFIANCA_RUIDOSO`);
- e pico ≥ 1,0 × o fundo (`NIVEL_RUIDOSO`).

Essas decisões aparecem no log com `; via ruido`. Com `FECHAR_APOS_COMANDO_RUIDOSO = true`, cada comando decidido assim fecha a escuta e exige nova ativação.

Com o fundo alto e o sistema dormindo, "Controle" ativa com apenas 0,60 ponto (`PONTOS_ATIVACAO_RUIDOSO`), porque chega mais fraco ao modelo no meio do som da TV.

### 7. Palavra de ativação

O sistema fica **dormindo** até ouvir "Controle" (`PALAVRA_ATIVACAO`) ou até um botão ser apertado. Então:

- abre **6 s** para o comando (`TEMPO_ATIVO_MS`), com o LED verde;
- espera 300 ms (`PAUSA_ATIVACAO_MS`) antes de aceitar o comando;
- cada comando executado renova os 6 s (`MANTER_ATIVO`), o que permite, por exemplo, "aumentar" várias vezes;
- se o tempo acaba, o sistema volta a dormir e devolve o som da TV.

Dormindo, um comando reconhecido aparece no log como `ignorado` e não faz nada. Assim, um acionamento indevido exige **dois erros seguidos**: uma ativação falsa e, logo depois, um comando falso.

### 8. Ativação sem voz

| Entrada | Pino | Comportamento |
|---|---|---|
| Controlinho infravermelho | GPIO4 (KY-022) | código NEC `CODIGO_BOTAO_IR` (`0xFFC23D`) |
| Botão BOOT | GPIO0 | conta só no momento de apertar |
| Botão externo | GPIO5 | conta só no momento de apertar |

- Dormindo, o aperto **ativa** (igual a dizer "Controle").
- Escutando, o aperto **cancela**: devolve o som e volta a dormir.
- Apertos com menos de 1 s de intervalo são ignorados (`INTERVALO_BOTAO_MS`), porque o controlinho às vezes repete o sinal.
- Antes de mandar o MUTE, o firmware espera o controlinho ficar 400 ms sem transmitir (`IR_LIVRE_MS`, no máximo 1,5 s). Os dois sinais ao mesmo tempo confundiriam a TV.
- Todo código NEC recebido que não seja da própria placa (prefixos `0x57E3` e `0x60F7`) aparece no log como `IR recebido: 0x...`. Isso ajuda a descobrir o código de outro controle.
- No modo de teste, os botões ficam desligados.

### 9. Emudecer a TV ao ativar

Com `SILENCIAR_AO_ATIVAR = true`, toda ativação manda MUTE para a TV, e o comando é ouvido com a sala quieta. As exceções são:

- se a própria placa já emudeceu a TV;
- se a TV foi desligada por "Desligar" (até ela ser ligada por "Ligar").

Com `SILENCIAR_SO_COM_RUIDO = true`, só emudece quando o fundo é ≥ 2.000.

Depois do MUTE, o firmware espera 700 ms (`ESPERA_MUDO_MS`) antes de ouvir o comando.

O som é devolvido (outro MUTE):

- antes de executar o comando, inclusive antes de "Ligar" e "Desligar", porque a TV guarda o estado de mudo ao desligar;
- quando a escuta é cancelada;
- quando o tempo de 6 s acaba.

Exceção: se o comando for **"Silêncio"** com a TV já muda pela placa, nada é enviado e a TV fica muda.

### 10. Conferência do MUTE pelo microfone

O MUTE da TV **só alterna** o estado, e a TV não informa se está muda. Se um MUTE se perder (LED tapado, por exemplo), mandar outro para "devolver o som" deixaria a TV muda. Por isso, o microfone confere:

1. **Antes do MUTE**, o firmware guarda o **nível da TV**: o trecho de 125 ms mais baixo do último segundo. A voz tem pausas e a TV não, então o mínimo representa a TV.
2. **Conferência cedo** (de 0,3 a 1,1 s depois do MUTE, antes de a pessoa falar):
   - o MUTE é dado como perdido se o trecho mais baixo continua ≥ 70% do nível anterior (`FATOR_SEM_MUDO`) e nenhum trecho passou de 1,6 × o nível anterior (`FATOR_TEVE_FALA`, que indicaria fala);
   - nesse caso, o firmware manda o MUTE de novo, **uma única vez**, e estende a escuta em 1 s.
3. **Na devolução do som:** se o trecho mais baixo desde o MUTE ficou ≥ 70% do nível anterior, a TV nunca calou. O firmware **não manda nada** e avisa `MUDO NAO TINHA PEGADO ... Confira o LED.`. Na dúvida, devolve normalmente.

A conferência só vale se a TV estava audível antes: nível ≥ 400 (`NIVEL_TV_MINIMO`). Com a TV muito baixa, não dá para medir.

### 11. Ações

Definidas em `executar()`, com os códigos de `codigos_ir.h`:

| Comando | Envio |
|---|---|
| Ligar | `TV_LIGAR` (código discreto "só ligar") |
| Desligar | `TV_DESLIGAR` (código discreto "só desligar") |
| Aumentar | `TV_VOL_MAIS` × 3 (`PASSOS_DE_VOLUME`), 120 ms entre envios |
| Diminuir | `TV_VOL_MENOS` × 3 |
| Silencio | `TV_MUDO` |
| Proximo | `RX_CANAL_MAIS` (receptor) |
| Voltar | `RX_CANAL_MENOS` (receptor) |
| Confirmar | `RX_OK` (receptor) |
| Mudar | nada (`MUDAR_ATIVO = false`); com `true`, alterna HDMI 1, 2 e 3 |
| Controle | ativação |

Com `RECEPTOR_NA_ENERGIA = true`, "Ligar" e "Desligar" também mandam o código de energia do receptor. Esse código só alterna, e o firmware não sabe se o receptor está ligado. Por isso, a opção fica desligada e o receptor permanece sempre ligado.

### 12. Modo de teste com gabarito

Enviando `T` ou `T<n>` pela serial (o `relatorio.py` faz isso), começa uma bateria:

- cada uma das 10 palavras é pedida `n` vezes (1 a 10; padrão 3), em ordem aleatória;
- o primeiro pedido vem 3 s depois;
- cada pedido aparece como `[k/total] Fale agora: Palavra`, com o LED verde, e dá 5 s para falar (`TESTE_TEMPO_MS`);
- o resultado aparece como `pedido X -> reconhecido Y  [CERTO | ERRADO | NAO OUVIU]`;
- entre um pedido e outro há 1,5 s com o LED apagado;
- no fim, saem a tabela de acertos e a matriz de confusão em CSV, e o firmware volta ao uso normal.

No modo de teste, **nenhum infravermelho é enviado**, a palavra de ativação não é exigida e os botões ficam desligados. Com `MODO_TESTE = true`, a bateria começa sozinha na partida.

## Linhas do log

O `relatorio.py` lê estas linhas; mantenha o formato se alterar o firmware.

| Linha | Quando |
|---|---|
| `  nivel N (fundo F) \| Classe 0.xx \| fala inteira, D ms` | janela em que o modelo viu uma palavra, janela inteira, decisão ou uma a cada segundo; o final pode ser `pedaco de fala` ou `-` |
| `>>> ATIVADO por Controle (pontos P em J janelas): fale o comando` | ativação por voz |
| `>>> ATIVADO por controle: fale o comando` | ativação pelo controlinho (ou `BOOT`, `botao externo`) |
| `>>> CANCELADO por ...` | botão apertado com a escuta aberta |
| `>>> COMANDO: Nome (pontos P em J janelas[; via ruido]) -> ação` | comando executado |
| `    Nome ignorado (pontos P[; via ruido]): diga "Controle" antes` | comando ouvido com o sistema dormindo |
| `    fala descartada em J janelas: melhor comando X com P, desconhecido com Q` | fala sem comando claro |
| `    TV silenciada para ouvir o comando (TV antes N, fundo F)` | MUTE ao ativar |
| `    conferencia: ...` / `MUDO NAO PEGOU ...` | conferência cedo do MUTE |
| `    som da TV devolvido (...)` / `MUDO NAO TINHA PEGADO ...` | devolução do som |
| `    tempo esgotado: aguardando "Controle" de novo` | fim dos 6 s |
| `    IR recebido: 0x...` | código NEC de outro controle |

## Ajustes (`config.h`)

| Grupo | Constante | Valor | Efeito |
|---|---|---|---|
| Áudio | `GANHO_BITS` | 13 | 16 = sem ganho; 14 = 4×; 13 = 8×; 12 = 16× (satura de perto) |
| Decisão | `LIMIAR` | 0,50 | confiança mínima para uma janela pontuar |
| | `PONTOS_MINIMOS` | 0,85 | pontos mínimos do comando vencedor |
| | `JANELAS_DECISAO` | 3 | janelas inteiras para decidir cedo |
| | `JANELAS_MAXIMO` | 7 | limite de janelas por fala |
| | `JANELAS_FORA` | 2 | janelas sem fala inteira que encerram a fala |
| | `CORTE_PERCENTUAL` | 20 | % do pico que define "quadro com som" |
| | `CORTE_SOBRE_FUNDO` | 1,5 | o quadro também precisa passar deste múltiplo do fundo |
| | `SILENCIO_ANTES_MS` / `SILENCIO_DEPOIS_MS` | 20 / 100 | silêncio exigido em volta da palavra |
| | `DURACAO_MINIMA_MS` | 120 | duração mínima da fala |
| | `FATOR_SOBRE_FUNDO` | 1,5 | a janela precisa passar deste múltiplo do fundo |
| | `PAUSA_MS` / `PAUSA_DESCARTE_MS` | 1200 / 250 | pausas depois de decidir e de descartar |
| Ruído | `USAR_MODO_RUIDOSO` | true | liga o modo ruidoso |
| | `FUNDO_RUIDOSO` | 2000 | fundo a partir do qual o modo vale |
| | `CONFIANCA_RUIDOSO` | 0,85 | confiança mínima por janela |
| | `JANELAS_RUIDOSO` | 2 | janelas seguidas com a mesma classe |
| | `NIVEL_RUIDOSO` | 1,0 | pico mínimo em relação ao fundo |
| | `FECHAR_APOS_COMANDO_RUIDOSO` | true | no ruído, cada comando exige nova ativação |
| | `PONTOS_ATIVACAO_RUIDOSO` | 0,60 | pontos para "Controle" ativar no ruído |
| Ativação | `USAR_ATIVACAO` | true | false = comandos valem direto, sem "Controle" |
| | `PALAVRA_ATIVACAO` | "controle" | classe que ativa |
| | `TEMPO_ATIVO_MS` | 6000 | tempo para o comando |
| | `MANTER_ATIVO` | true | cada comando renova o tempo |
| | `PAUSA_ATIVACAO_MS` | 300 | pausa depois de ativar |
| Botões | `ATIVAR_POR_IR` | true | ativa pelo controlinho |
| | `CODIGO_BOTAO_IR` | 0xFFC23D | código do botão do controlinho |
| | `ATIVAR_POR_BOOT` | true | ativa pelos botões físicos |
| | `PINOS_BOTAO` | {0, 5} | BOOT e botão externo |
| | `INTERVALO_BOTAO_MS` | 1000 | ignora apertos repetidos |
| | `IR_LIVRE_MS` | 400 | espera o controlinho parar |
| MUTE | `SILENCIAR_AO_ATIVAR` | true | emudece a TV ao ativar |
| | `SILENCIAR_SO_COM_RUIDO` | false | true = só com fundo ≥ `FUNDO_SILENCIAR` |
| | `FUNDO_SILENCIAR` | 2000 | ver acima |
| | `ESPERA_MUDO_MS` | 700 | espera a TV calar |
| | `VERIFICAR_MUDO` | true | confere o MUTE pelo microfone |
| | `FATOR_SEM_MUDO` | 0,70 | "não calou" se o mínimo ficou acima disto |
| | `NIVEL_TV_MINIMO` | 400 | nível mínimo da TV para conferir |
| | `FATOR_TEVE_FALA` | 1,6 | indica fala durante a conferência cedo |
| | `CONFERIR_DE_MS` / `CONFERIR_ATE_MS` | 300 / 1100 | janela da conferência cedo |
| Ações | `PASSOS_DE_VOLUME` | 3 | envios por comando de volume |
| | `RECEPTOR_NA_ENERGIA` | false | liga/desliga também o receptor |
| | `MUDAR_ATIVO` | false | "Mudar" troca de HDMI |
| Teste | `MODO_TESTE` | false | começa testando na partida |
| | `TESTE_REPETICOES` | 3 | repetições por palavra |
| | `TESTE_TEMPO_MS` | 5000 | tempo para falar |
| Log | `MOSTRAR_STATUS` | true | linhas `nivel ...` |

## Códigos infravermelhos

Os códigos estão em `src/codigos_ir.h`. Todos usam o protocolo NEC de 32 bits e estão escritos na ordem de bits da biblioteca IRremoteESP8266.

**Televisão AOC Roku TV** (endereço NEC `0xC7EA`; prefixo `0x57E3` na ordem de bits da biblioteca):

| Constante | Código | Origem |
|---|---|---|
| `TV_LIGAR` (só liga) | `0x57E36897` | lista pública de TCL Roku TV |
| `TV_DESLIGAR` (só desliga) | `0x57E318E7` | lista pública de TCL Roku TV |
| `TV_VOL_MAIS` | `0x57E3F00F` | controle original |
| `TV_VOL_MENOS` | `0x57E308F7` | controle original |
| `TV_MUDO` (alterna) | `0x57E304FB` | controle original |
| `TV_HDMI` 1, 2, 3 | `0x57E3847B`, `0x57E344BB`, `0x57E3C43B` | lista pública de TCL Roku TV |

**Receptor / TV Box** (endereço NEC `0xEF06`; prefixo `0x60F7`):

| Constante | Código |
|---|---|
| `RX_ENERGIA` (alterna) | `0x60F73BC4` |
| `RX_CANAL_MAIS` | `0x60F753AC` |
| `RX_CANAL_MENOS` | `0x60F74BB4` |
| `RX_OK` | `0x60F7738C` |

Os códigos marcados como "controle original" foram lidos do controle da TV com o firmware [`captura_ir`](captura_ir.md). Os discretos de ligar, desligar e HDMI não existem no controle original. Eles vêm de uma lista publicada para televisores TCL com Roku TV, que usam o mesmo endereço, e todos funcionaram na AOC nos testes com o [`envio_ir`](envio_ir.md). Nessa lista, o "só ligar" aparece como `16E9`, porque a IRremoteESP8266 escreve os bits na ordem inversa.

Os códigos discretos evitam o problema do código de energia alternado: com ele, o firmware precisaria saber se a TV está ligada.

Como os endereços da TV e do receptor são diferentes, cada aparelho obedece só aos próprios códigos, mesmo recebendo todos.

## Adaptar para outros aparelhos

1. Capture os códigos com o firmware [`captura_ir`](captura_ir.md). Com o `controle_voz` gravado, também dá para ver os códigos NEC: ele imprime `IR recebido: 0x...` para todo código que não seja dele mesmo.
2. Teste os códigos com o [`envio_ir`](envio_ir.md), inclusive códigos discretos de ligar e desligar, se existirem.
3. Troque os valores em `codigos_ir.h`. Se o protocolo não for NEC, troque `emissor.sendNEC` em `enviar()` pela função do protocolo na IRremoteESP8266.
4. Atualize `PREFIXO_TV` e `PREFIXO_RECEPTOR` (os 16 bits mais altos dos códigos), que servem para ignorar os próprios envios.

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `ERRO: nao consegui iniciar o microfone (I2S)` | pinos ou alimentação do INMP441 | conferir SCK, WS, SD e VDD |
| `nivel 0 (fundo 0)` em todas as linhas | microfone sem sinal | conferir a fiação; L/R deve ir ao GND |
| picos em 32767 | saturação | afastar a placa da fonte ou usar `GANHO_BITS = 14` |
| `** LENTO DEMAIS **` | modelo pesado demais | modelo menor ou passo maior (exige recalibrar a regra) |
| `MUDO NAO TINHA PEGADO` | IR não chegou à TV | apontar os LEDs para a TV e remover obstáculos |
| comando reconhecido mas sem efeito | código ou protocolo errado | testar o código com o [`envio_ir`](envio_ir.md) |
| nada reconhecido com a TV alta | voz abaixo do som da TV | usar o botão: a TV emudece e o comando é ouvido |
