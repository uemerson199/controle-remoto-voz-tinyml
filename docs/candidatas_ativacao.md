# `scripts/dados/candidatas_ativacao.py`

Ajuda a escolher uma **palavra de ativação** com mais gravações reais no MSWC.

A palavra usada no projeto, "Controle", tem só 17 clipes de 10 locutores no MSWC em português. Em testes informais, ela falhou com frequência com pessoas que não gravaram dados de treino. Uma palavra com mais vozes reais tende a generalizar melhor.

## Requisitos

Só a biblioteca padrão do Python. Precisa da tabela gerada por:

```bash
python scripts/dados/coletar_dados.py --so-contar
```

## Uso

Na raiz do repositório:

```bash
python scripts/dados/candidatas_ativacao.py
python scripts/dados/candidatas_ativacao.py --min-locutores 40 --top 80
```

## Opções

| Opção | Padrão | Efeito |
|---|---|---|
| `--csv` | `contagem_todas_palavras.csv` | tabela do `coletar_dados.py` |
| `--min-locutores` | 30 | mínimo de locutores na lista 2 |
| `--min-silabas` | 3 | mínimo de sílabas na lista 2 |
| `--top` | 60 | tamanho da lista 2 |

## Saída

**Lista 1:** palavras que fazem sentido como ativação ("comando", "sistema", "atenção", "assistente"...), com clipes, locutores e sílabas, ordenadas por locutores. Palavras ausentes no MSWC aparecem com zero.

**Lista 2:** as palavras com mais locutores que tenham pelo menos `--min-silabas` sílabas e `--min-locutores` locutores. Excluem-se:

- palavras funcionais ("para", "mais", "você"...), que aparecem o tempo todo na fala e disparariam a ativação;
- palavras com números ou símbolos.

As sílabas são aproximadas: cada grupo de vogais conta como uma.

## Critérios sugeridos

- pelo menos 150 clipes e 50 locutores;
- 3 sílabas ou mais;
- som diferente dos 9 comandos;
- pouco frequente em TV e conversa (palavras muito frequentes no MSWC também são frequentes na fala e disparam mais);
- fácil de dizer para uma pessoa idosa.

## Resultado no projeto

A busca apontou "sistema" (69 clipes, 32 locutores). Um modelo treinado com "Sistema" no lugar de "Controle" teve resultado pior e não foi adotado; o modelo final manteve "Controle", e a falha com outras vozes ficou registrada como limitação. Trocar a palavra exige:

- refazer a classe;
- retreinar o modelo;
- ajustar `PALAVRA_ATIVACAO` e `TESTE_PALAVRAS` no firmware;
- refazer os testes na placa.
