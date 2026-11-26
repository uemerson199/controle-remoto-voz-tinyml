# `scripts/avaliacao/relatorio.py`

Roda uma **bateria de testes com a placa** (firmware [`controle_voz`](controle_voz.md)), grava tudo o que ela escreve e gera um relatório em Markdown. Foi com ele que foram medidos o acerto com voz real e os acionamentos indevidos do TCC.

## Requisitos

```bash
pip install pyserial
```

- Placa com o firmware `controle_voz`.
- **Monitor serial fechado.**

## Uso

Na raiz do repositório:

```bash
python scripts/avaliacao/relatorio.py
```

O script pergunta:

1. **Cenário**: uma descrição curta, que vira o nome da pasta (ex.: `silencio 1m`, `tv ligada vol25`).
2. **Tipo**: `1` = teste com gabarito; `2` = uso livre.
3. **Repetições por palavra** (só no tipo 1): de 1 a 10. Com 5, são 50 tentativas.

Ao abrir a porta, o script **reinicia a placa** (como o esptool, pelos sinais DTR e RTS). Assim, o log começa com o cabeçalho `MODELO`, `CLASSES` e `CONFIG`, que registra o modelo e os ajustes usados.

### Opções

| Opção | Efeito |
|---|---|
| `--porta` | porta da placa (padrão: a primeira `/dev/ttyUSB*` ou `/dev/ttyACM*`) |
| `--cenario`, `--tipo` | respondem às perguntas pela linha de comando |
| `--log ARQUIVO` | refaz o `relatorio.md` a partir de um `log_completo.txt`, sem placa |

## Tipo 1: teste com gabarito

O script manda `T<repetições>` e a placa entra no modo de teste:

1. aparece **FALE AGORA: PALAVRA**, com um bipe e o LED da placa verde;
2. fale a palavra **uma vez**; uma contagem regressiva mostra os 5 s;
3. aparece o resultado (`certo`, `errado: entendeu X` ou `nao ouviu nada`) e **aguarde, não fale**, com o LED apagado;
4. ao fim das palavras, a placa imprime a tabela e volta ao uso normal.

Nenhum infravermelho é enviado.

O relatório traz:

- **resultado geral:** certas, trocadas por outro comando (o erro grave, que executaria uma ação errada) e sem resposta (o erro seguro);
- **tabela por palavra**, das piores para as melhores, com as trocas;
- **matriz de confusão** (linha = pedido, coluna = reconhecido);
- **tentativas com erro**, com pico, fundo, duração da fala, janelas inteiras e a decisão da placa (pontos do vencedor, do segundo colocado e do Desconhecido);
- **pico mediano das falas certas**, para comparar o volume entre sessões;
- **todas as tentativas**, uma por linha.

## Tipo 2: uso livre

O controle funciona normalmente e envia infravermelho. O script registra tudo até Ctrl+C.

- Sempre que **você** falar com o controle, digite no terminal o que disse e aperte Enter (ou só Enter).
- Eventos da placa até **8 s** depois de uma anotação contam como **provocados** (`JANELA_ANOTACAO_S`); o resto conta como **sozinho**.

O relatório traz:

| Evento | Significado |
|---|---|
| `ATIVADO` sozinho | ativação por voz sem ninguém dizer "Controle" (ativação indevida) |
| `COMANDO` sozinho | comando executado sem ninguém falar (o erro crítico) |
| `ignorado` sozinho | comando reconhecido no som de fundo e barrado porque o sistema estava dormindo |

Para cada um, a contagem por hora, a lista dos disparos sem anotação, as classes que mais disparam sozinhas, suas anotações e o que a placa fez em seguida, e a mediana, o mínimo e o máximo do fundo.

### Teste passivo de acionamentos indevidos

Para medir acionamentos indevidos, rode o tipo 2 **sem falar e sem anotar**, com a fonte de som ligada (TV, conversa gravada). Assim, tudo o que acontecer é indevido. Cuidados:

- **Eventos de preparação.** Se você ligar a TV pelo próprio controle no começo, esse comando aparece como "sozinho": desconte-o.
- **Ativações por botão.** As do controlinho (`ATIVADO por controle: fale o comando`) não entram na contagem de `ATIVADO`, porque não têm pontos.
- **Microfone mudo.** Confira se o fundo não ficou em 0 o tempo todo: isso indica fio solto, e o teste não vale.
- **Zero ocorrências não garantem taxa zero.** Com zero eventos em T horas, a regra de três (Hanley; Lippman-Hand, 1983) dá um limite superior de 95% de cerca de 3/T eventos por hora. Por exemplo, 19,4 min dão no máximo cerca de 9 por hora.

## Arquivos gerados

```
relatorios/<AAAAMMDD_HHMM>_<cenario>/
├── log_completo.txt   cada linha com o tempo em segundos; ">>" marca suas anotações
└── relatorio.md       o relatório
```

## Refazer um relatório

```bash
python scripts/avaliacao/relatorio.py --log relatorios/20261102_1400_silencio_1m_a/log_completo.txt
```

O tipo é detectado sozinho: se houver pedidos `Fale agora`, é tipo 1. O título usa o nome da pasta, a menos que você passe `--cenario`.

## Intervalo de confiança do acerto

O script não calcula intervalos. No TCC, o acerto de várias baterias foi somado e o intervalo de 95% foi calculado pelo método de Wilson (1927). Por exemplo, 183 de 200 dão de 86,8% a 94,6%.

## Linhas que o script reconhece

As expressões regulares no início do arquivo (`RE_PEDIDO`, `RE_RESULTADO`, `RE_STATUS`, `RE_COMANDO`, `RE_ATIVADO`, `RE_IGNORADO`, `RE_DESCARTE`, `RE_FALA`) correspondem às linhas do firmware listadas em [controle_voz.md](controle_voz.md#linhas-do-log). Se mudar o texto de alguma mensagem no firmware, ajuste a expressão correspondente.
