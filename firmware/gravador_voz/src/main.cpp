// Gravador de voz: capta o audio pelo INMP441 e manda para o computador, onde o
// gravar.py salva em WAV. As gravacoes saem com o mesmo microfone e o mesmo ganho
// do controle.
//
// Comandos pela serial:
//   P            responde @@PRONTO
//   G            espera uma fala e manda 1 s com ela dentro
//   R <segundos> grava audio continuo (som de TV, ambiente) e manda

#include <Arduino.h>
#include "driver/i2s.h"
#include "mbedtls/base64.h"

#define PINO_SCK 42
#define PINO_WS  41
#define PINO_SD  40
#define PORTA_I2S I2S_NUM_0

// Mantenha iguais aos do firmware controle_voz
const int TAXA = 16000;
const int GANHO_BITS = 13;
const float FATOR_SOBRE_FUNDO = 1.5f;
const int CORTE_PERCENTUAL = 20;
const float CORTE_SOBRE_FUNDO = 1.5f;
const int SILENCIO_DEPOIS_MS = 100;
const int SILENCIO_ANTES_MS = 20;
const int DURACAO_MINIMA_MS = 120;
const int PASSOS_DE_ESPERA = 2;          // depois que a fala fica inteira, espera 2 x 125 ms
const uint32_t TEMPO_PARA_FALAR_MS = 6000;

const int N = TAXA;            // 1 s
const int PASSO = N / 8;       // 125 ms

static int16_t janela[N];
static int32_t bruto[512];
static float fundo = 0;

static bool iniciar_microfone() {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  cfg.sample_rate = TAXA;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.intr_alloc_flags = 0;
  cfg.dma_buf_count = 16;
  cfg.dma_buf_len = 512;
  cfg.use_apll = false;

  i2s_pin_config_t pinos = {};
  pinos.mck_io_num = I2S_PIN_NO_CHANGE;
  pinos.bck_io_num = PINO_SCK;
  pinos.ws_io_num = PINO_WS;
  pinos.data_out_num = I2S_PIN_NO_CHANGE;
  pinos.data_in_num = PINO_SD;

  if (i2s_driver_install(PORTA_I2S, &cfg, 0, NULL) != ESP_OK) return false;
  if (i2s_set_pin(PORTA_I2S, &pinos) != ESP_OK) return false;
  i2s_zero_dma_buffer(PORTA_I2S);
  return true;
}

static void ler_audio(int16_t *destino, int n) {
  int feitos = 0;
  while (feitos < n) {
    int pedir = n - feitos;
    if (pedir > 512) pedir = 512;
    size_t lidos = 0;
    i2s_read(PORTA_I2S, bruto, pedir * sizeof(int32_t), &lidos, portMAX_DELAY);
    int amostras = lidos / sizeof(int32_t);
    for (int i = 0; i < amostras; i++) {
      int32_t v = bruto[i] >> GANHO_BITS;
      if (v > 32767) v = 32767;
      if (v < -32768) v = -32768;
      destino[feitos + i] = (int16_t)v;
    }
    feitos += amostras;
  }
}

static int pico_de(const int16_t *x, int n) {
  int pico = 0;
  for (int i = 0; i < n; i++) {
    int a = abs(x[i]);
    if (a > pico) pico = a;
  }
  return pico;
}

// Mesma regra do controle_voz: a fala esta inteira dentro da janela?
static bool fala_inteira(int pico, int *duracao_ms) {
  const int QUADRO = TAXA / 50;   // 20 ms
  const int total = N / QUADRO;
  int corte = (int)((long)pico * CORTE_PERCENTUAL / 100);
  if (corte < (int)(CORTE_SOBRE_FUNDO * fundo)) corte = (int)(CORTE_SOBRE_FUNDO * fundo);
  int primeiro = -1, ultimo = -1;
  for (int q = 0; q < total; q++) {
    if (pico_de(janela + q * QUADRO, QUADRO) >= corte) {
      if (primeiro < 0) primeiro = q;
      ultimo = q;
    }
  }
  if (primeiro < 0) return false;
  *duracao_ms = (ultimo - primeiro + 1) * 20;
  return primeiro * 20 >= SILENCIO_ANTES_MS && (total - 1 - ultimo) * 20 >= SILENCIO_DEPOIS_MS
         && *duracao_ms >= DURACAO_MINIMA_MS;
}

// Avanca a janela 125 ms e atualiza o som de fundo. Devolve o pico.
static int avancar_janela() {
  memmove(janela, janela + PASSO, (N - PASSO) * sizeof(int16_t));
  ler_audio(janela + (N - PASSO), PASSO);
  int pico = pico_de(janela, N);
  if (fundo == 0) fundo = pico;
  fundo += (pico - fundo) * (pico < FATOR_SOBRE_FUNDO * fundo ? 0.05f : 0.005f);
  return pico;
}

// Manda amostras para o computador em linhas de base64.
static void enviar_audio(const int16_t *x, int n, int pico, int duracao_ms) {
  static unsigned char saida[1100];
  Serial.printf("@@AUDIO %d pico=%d fundo=%d duracao=%d\n", n, pico, (int)fundo, duracao_ms);
  const unsigned char *bytes = (const unsigned char *)x;
  size_t total = (size_t)n * 2;
  for (size_t pos = 0; pos < total; pos += 768) {
    size_t tam = total - pos < 768 ? total - pos : 768;
    size_t escritos = 0;
    mbedtls_base64_encode(saida, sizeof(saida), &escritos, bytes + pos, tam);
    Serial.print("@@D ");
    Serial.write(saida, escritos);
    Serial.print('\n');
  }
  Serial.println("@@FIM");
  Serial.flush();
}

static void gravar_fala() {
  uint32_t prazo = millis() + TEMPO_PARA_FALAR_MS;
  int espera = -1, pico_fala = 0, duracao_fala = 0;
  while (millis() < prazo) {
    int pico = avancar_janela();
    int duracao = 0;
    bool inteira = pico >= FATOR_SOBRE_FUNDO * fundo && fala_inteira(pico, &duracao);
    if (espera < 0) {
      if (inteira) {
        espera = PASSOS_DE_ESPERA;
        pico_fala = pico;
        duracao_fala = duracao;
      }
    } else if (--espera <= 0) {      // deixa a palavra chegar perto do meio da janela
      enviar_audio(janela, N, pico_fala, duracao_fala);
      ler_audio(janela, N);          // descarta o que acumulou durante o envio
      return;
    }
  }
  Serial.println("@@TIMEOUT");
}

static void gravar_continuo(int segundos) {
  if (segundos < 1) segundos = 1;
  if (segundos > 60) segundos = 60;
  size_t n = (size_t)segundos * TAXA;
  int16_t *buf = (int16_t *)ps_malloc(n * 2);
  if (!buf) buf = (int16_t *)malloc(n * 2);
  if (!buf) {
    Serial.println("@@ERRO sem memoria para esse tempo; tente menos segundos");
    return;
  }
  i2s_zero_dma_buffer(PORTA_I2S);
  ler_audio(buf, n);
  enviar_audio(buf, n, pico_de(buf, n), segundos * 1000);
  free(buf);
  ler_audio(janela, N);
}

void setup() {
  Serial.begin(921600);
  delay(800);
  if (!iniciar_microfone()) {
    Serial.println("@@ERRO microfone (I2S) nao iniciou");
    while (true) delay(1000);
  }
  ler_audio(janela, N);   // descarta os primeiros 2 s
  ler_audio(janela, N);
  fundo = pico_de(janela, N);
  Serial.println("@@PRONTO");
}

void loop() {
  avancar_janela();       // mantem o fundo atualizado enquanto espera comandos
  if (!Serial.available()) return;
  String linha = Serial.readStringUntil('\n');
  linha.trim();
  if (linha == "P") {
    Serial.println("@@PRONTO");
  } else if (linha == "G") {
    gravar_fala();
  } else if (linha.startsWith("R")) {
    gravar_continuo(linha.substring(1).toInt());
  } else if (linha.length() > 0) {
    Serial.println("@@ERRO comando desconhecido");
  }
}