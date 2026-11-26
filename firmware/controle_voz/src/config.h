#pragma once

#include <stdint.h>

// Pinos ----------------------------------------------------------------------
#define PINO_SCK 42          // INMP441
#define PINO_WS  41
#define PINO_SD  40
#define PINO_LED_IR 18       // base do transistor que aciona os LEDs infravermelhos
const uint16_t PINO_RECEPTOR_IR = 4;         // KY-022
const int PINOS_BOTAO[] = {0, 5};            // GPIO0 = BOOT da placa; GPIO5 = botao externo
const int PINO_LED_RGB = 48;                 // LED da placa (-1 = sem LED)

// Audio ----------------------------------------------------------------------
const int GANHO_BITS = 13;                   // 24 bits do INMP441 -> 16 bits; 13 = ganho de 8x

// Regra de decisao por fala inteira -----------------------------------------
const float LIMIAR = 0.50f;                  // confianca minima para uma janela pontuar
const int JANELAS_DECISAO = 3;               // com 3 janelas inteiras, decide se um comando lidera
const int JANELAS_MAXIMO = 7;                // sem comando claro, acompanha a fala ate 7 janelas
const int JANELAS_FORA = 2;                  // 2 janelas seguidas sem fala inteira encerram a fala
const float PONTOS_MINIMOS = 0.85f;          // soma de confiancas exigida do comando vencedor
const int CORTE_PERCENTUAL = 20;             // quadro "com som": acima de 20% do pico da janela...
const float CORTE_SOBRE_FUNDO = 1.5f;        // ...e acima de 1,5x o som de fundo
const int SILENCIO_ANTES_MS = 20;
const int SILENCIO_DEPOIS_MS = 100;
const int DURACAO_MINIMA_MS = 120;
const float FATOR_SOBRE_FUNDO = 1.5f;        // a fala precisa ser 1,5x mais alta que o fundo
const uint32_t PAUSA_MS = 1200;              // depois de um comando
const uint32_t PAUSA_DESCARTE_MS = 250;      // depois de uma fala descartada

// Modo ruidoso: com fundo alto, a mesma classe em janelas seguidas tambem decide
const bool USAR_MODO_RUIDOSO = true;
const int FUNDO_RUIDOSO = 2000;
const float CONFIANCA_RUIDOSO = 0.85f;
const int JANELAS_RUIDOSO = 2;
const float NIVEL_RUIDOSO = 1.0f;
const bool FECHAR_APOS_COMANDO_RUIDOSO = true;   // no ruido, cada comando exige nova ativacao
const float PONTOS_ATIVACAO_RUIDOSO = 0.60f;     // "Controle" no ruido ativa com menos pontos

// Palavra de ativacao --------------------------------------------------------
const bool USAR_ATIVACAO = true;
const char *const PALAVRA_ATIVACAO = "controle";
const uint32_t TEMPO_ATIVO_MS = 6000;
const bool MANTER_ATIVO = true;              // cada comando renova os 6 s
const uint32_t PAUSA_ATIVACAO_MS = 300;

// Ativacao sem voz -----------------------------------------------------------
const bool ATIVAR_POR_IR = true;
const uint64_t CODIGO_BOTAO_IR = 0xFFC23D;   // PLAY/PAUSE do controlinho "Car mp3"
const bool ATIVAR_POR_BOOT = true;           // botoes fisicos de PINOS_BOTAO
const uint32_t INTERVALO_BOTAO_MS = 1000;    // apertos mais proximos que isso sao ignorados
const uint32_t IR_LIVRE_MS = 400;            // espera o controlinho parar antes de enviar o MUTE

// Emudecer a TV ao ativar ----------------------------------------------------
const bool SILENCIAR_AO_ATIVAR = true;
const bool SILENCIAR_SO_COM_RUIDO = false;   // true = so emudece com fundo >= FUNDO_SILENCIAR
const int FUNDO_SILENCIAR = 2000;
const uint32_t ESPERA_MUDO_MS = 700;         // tempo para a TV calar antes de ouvir o comando

// Conferencia do MUTE pelo microfone (o MUTE da TV so alterna o estado)
const bool VERIFICAR_MUDO = true;
const float FATOR_SEM_MUDO = 0.70f;          // trecho mais baixo >= 70% do de antes = TV nao calou
const int NIVEL_TV_MINIMO = 400;             // abaixo disso a TV esta baixa demais para medir
const float FATOR_TEVE_FALA = 1.6f;          // trecho acima de 1,6x o de antes = alguem falou
const uint32_t CONFERIR_DE_MS = 300;
const uint32_t CONFERIR_ATE_MS = 1100;

// Acoes ----------------------------------------------------------------------
const int PASSOS_DE_VOLUME = 3;
const bool RECEPTOR_NA_ENERGIA = false;      // o receptor so tem codigo de energia alternado
const bool MUDAR_ATIVO = false;              // "Mudar" (troca de HDMI) sem acao

// Modo de teste com gabarito (iniciado pelo relatorio.py com "T<n>" na serial)
const bool MODO_TESTE = false;
const int TESTE_REPETICOES = 3;
const uint32_t TESTE_TEMPO_MS = 5000;

const bool MOSTRAR_STATUS = true;
