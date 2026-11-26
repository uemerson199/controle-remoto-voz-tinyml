# Controle remoto por voz offline com TinyML

Controle remoto assistivo que reconhece comandos de voz em português **inteiramente em um microcontrolador ESP32-S3**, sem internet, e envia os comandos por infravermelho para uma televisão e um receptor de TV.

Projeto desenvolvido como Trabalho de Conclusão de Curso no IFSULDEMINAS, Campus Poços de Caldas.

- **Autor:** Uemerson Ribeiro Viajante
- **Orientador:** Luiz Carlos Branquinho Caixeta Ferreira

---

## Sumário

1. [Como funciona](#como-funciona)
2. [Resultados](#resultados)
3. [Estrutura do repositório](#estrutura-do-repositório)
4. [Hardware](#hardware)
5. [Início rápido: gravar o controle na placa](#início-rápido-gravar-o-controle-na-placa)
6. [Reproduzir o projeto do zero](#reproduzir-o-projeto-do-zero)
7. [Documentação de cada programa](#documentação-de-cada-programa)
8. [Limitações conhecidas](#limitações-conhecidas)
9. [Referências principais](#referências-principais)

---

## Como funciona

```
 microfone INMP441 ──I2S──► ESP32-S3 ──────────────────────────────────────────► LEDs IR ──► TV e receptor
                            │                                                  ▲
                            │ janela de 1 s, avança 125 ms                     │ código NEC
                            ▼                                                  │
                     MFCC (50 × 13) ──► DS-CNN int8 ──► regra de decisão ──► ativação ──► ação
                       ~44 ms            ~63 ms         (fala inteira)     ("Controle",
                                                                            botão ou
                                                                            controlinho)
```

1. O microfone digital **INMP441** é lido continuamente a 16 kHz.
2. A cada **125 ms**, o firmware forma uma janela com o **último segundo de áudio**.
3. A janela é resumida em **coeficientes MFCC** (50 quadros × 13 coeficientes) e classificada por uma rede **DS-CNN quantizada para 8 bits**, treinada no Edge Impulse.
4. Uma **regra de decisão** só aceita um comando quando a palavra aparece inteira na janela, com silêncio antes e depois. Ela soma as confianças de até três janelas.
5. Os comandos só valem depois da **palavra de ativação "Controle"** ou de um aperto de botão. Assim, um acionamento indevido exige dois erros seguidos.
6. Ao ativar, a **TV é emudecida** para o comando ser ouvido em silêncio. Depois, o som volta. O próprio microfone confere se o MUTE pegou.
7. O comando vira um **código infravermelho NEC** enviado por dois LEDs acionados por um transistor.

### Vocabulário

| Palavra | Ação |
|---|---|
| Controle | palavra de ativação (abre 6 s para o comando) |
| Ligar / Desligar | só ligar / só desligar a televisão |
| Aumentar / Diminuir | volume da televisão, 3 passos |
| Silêncio | mudo da televisão |
| Próximo / Voltar | canal + / canal − do receptor |
| Confirmar | OK do receptor |
| Mudar | sem ação na versão final |

O modelo tem ainda duas classes de rejeição: **Desconhecido** (outras palavras) e **`_noise_`** (ruído), num total de 12 classes.

---

## Resultados

Medidos com o modelo final (v4, DS-CNN) e o firmware v14.7. Os detalhes e as condições de cada teste estão no texto do TCC.

| Avaliação | Resultado |
|---|---|
| Comparação offline de 7 arquiteturas (int8, 3 sementes) | DS-CNN com a maior acurácia: **91,5 ± 0,2%** |
| Tempo por janela no ESP32-S3 | **108 ms** (MFCC 44 ms + rede 63 ms), dentro do passo de 125 ms; a LSTM levou 235 ms |
| Acerto com a voz do autor, em silêncio, a 1 m | **183 de 200** comandos (91,5%; intervalo de confiança de Wilson, 95%: 86,8% a 94,6%) |
| Sem a palavra "mudar" | 176 de 180 (97,8%); as 4 falhas foram "sem resposta" |
| Acionamentos indevidos: 19,4 min de conversa gravada | 0 ativações e 0 comandos indevidos |
| Acionamentos indevidos: 30,7 min de telejornal com a TV ligada | 0 comandos indevidos; 1 ativação indevida (só emudeceu a TV por 6 s); 35 comandos barrados pela palavra de ativação |

---

## Estrutura do repositório

```
.
├── firmware/                    projetos PlatformIO para o ESP32-S3
│   ├── controle_voz/            o controle remoto por voz (firmware final)
│   ├── gravador_voz/            grava áudio pelo microfone da placa (usado com gravar.py)
│   ├── captura_ir/              lê os códigos dos controles originais com o KY-022
│   └── envio_ir/                envia códigos de teste para a TV
├── scripts/
│   ├── dados/                   montagem do conjunto de dados
│   │   ├── coletar_dados.py         baixa o MSWC em português e separa as palavras
│   │   ├── gerar_sintetico.py       completa cada palavra com voz sintética
│   │   ├── baixar_ruido.py          baixa ruído real para a classe _noise_
│   │   ├── misturar_ruido.py        mistura o som da TV nas palavras
│   │   └── candidatas_ativacao.py   procura palavras de ativação com mais dados
│   ├── gravacao/
│   │   └── gravar.py                grava palavras e som de TV pela placa
│   ├── avaliacao/
│   │   ├── relatorio.py             baterias de teste com a placa e relatório
│   │   └── comparar_modelos.py      comparação offline de 7 arquiteturas
│   └── requirements.txt
└── docs/                        documentação detalhada de cada parte
```

---

## Hardware

| Componente | Função |
|---|---|
| ESP32-S3 N16R8 (16 MB de flash, 8 MB de PSRAM) | processamento |
| INMP441 | microfone digital I2S |
| 2 LEDs infravermelhos 940 nm + transistor NPN + resistores de 22 Ω e 1 kΩ | emissor infravermelho |
| KY-022 | receptor infravermelho (captura de códigos e controlinho de ativação) |
| Botão de pressão | ativação sem voz |

![Esquema elétrico](docs/img/esquema_eletrico.png)

As ligações estão detalhadas em [docs/hardware.md](docs/hardware.md).

---

## Início rápido: gravar o controle na placa

Requisitos: [VS Code](https://code.visualstudio.com/) com a extensão [PlatformIO](https://platformio.org/).

1. Monte o circuito de [docs/hardware.md](docs/hardware.md).
2. Confira se a biblioteca do modelo está em `firmware/controle_voz/lib/Keyword_inferencing/` (veja [docs/modelo.md](docs/modelo.md)).
3. Abra a pasta `firmware/controle_voz` no VS Code.
4. Ajuste os códigos infravermelhos em `src/codigos_ir.h` para os seus aparelhos (veja [docs/controle_voz.md](docs/controle_voz.md#códigos-infravermelhos) e [docs/captura_ir.md](docs/captura_ir.md)).
5. Clique em **Upload** e depois em **Monitor**. Na partida, a placa mostra a configuração e a linha `TEMPO por janela`.
6. Diga **"Controle"**: o LED da placa fica verde. Em seguida, diga o comando, por exemplo **"Aumentar"**.

A explicação completa do firmware está em [docs/controle_voz.md](docs/controle_voz.md).

---

## Reproduzir o projeto do zero

O guia [docs/reproduzir.md](docs/reproduzir.md) descreve cada etapa na ordem, com os comandos:

1. capturar e testar os códigos infravermelhos dos aparelhos;
2. montar o conjunto de dados (MSWC, voz sintética, ruído, gravações pela placa e misturas com o som da TV);
3. treinar o modelo no Edge Impulse e exportar a biblioteca;
4. gravar o firmware;
5. avaliar com baterias de teste e com a comparação de arquiteturas.

Os scripts em Python foram feitos para rodar **a partir da raiz do repositório**. Todos os dados gerados (áudios, downloads, relatórios) ficam em pastas que o `.gitignore` já exclui.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r scripts/requirements.txt
```

---

## Documentação de cada programa

| Parte | Documento |
|---|---|
| Hardware e ligações | [docs/hardware.md](docs/hardware.md) |
| Modelo (Edge Impulse, MFCC, DS-CNN) | [docs/modelo.md](docs/modelo.md) |
| Passo a passo completo | [docs/reproduzir.md](docs/reproduzir.md) |
| Firmware do controle | [docs/controle_voz.md](docs/controle_voz.md) |
| Firmware do gravador | [docs/gravador_voz.md](docs/gravador_voz.md) |
| Firmware de captura de IR | [docs/captura_ir.md](docs/captura_ir.md) |
| Firmware de envio de IR | [docs/envio_ir.md](docs/envio_ir.md) |
| `coletar_dados.py` | [docs/coletar_dados.md](docs/coletar_dados.md) |
| `gerar_sintetico.py` | [docs/gerar_sintetico.md](docs/gerar_sintetico.md) |
| `baixar_ruido.py` | [docs/baixar_ruido.md](docs/baixar_ruido.md) |
| `misturar_ruido.py` | [docs/misturar_ruido.md](docs/misturar_ruido.md) |
| `candidatas_ativacao.py` | [docs/candidatas_ativacao.md](docs/candidatas_ativacao.md) |
| `gravar.py` | [docs/gravar.md](docs/gravar.md) |
| `relatorio.py` | [docs/relatorio.md](docs/relatorio.md) |
| `comparar_modelos.py` | [docs/comparar_modelos.md](docs/comparar_modelos.md) |
