// Controle remoto por voz offline: reconhece comandos em portugues no ESP32-S3
// e envia os codigos infravermelhos para a televisao e o receptor.

#include <Arduino.h>
#include <IRremoteESP8266.h>
#include <IRsend.h>
#include <IRrecv.h>
#include <IRutils.h>
#include <Keyword_inferencing.h>
#include "driver/i2s.h"

#include "config.h"
#include "codigos_ir.h"

#define PORTA_I2S I2S_NUM_0

const int N = EI_CLASSIFIER_RAW_SAMPLE_COUNT;   // 1 s de audio
const int PASSO = N / 8;                        // a janela anda 125 ms por vez
const int N_BOTOES = sizeof(PINOS_BOTAO) / sizeof(PINOS_BOTAO[0]);

IRsend emissor(PINO_LED_IR);
IRrecv receptor_ir(PINO_RECEPTOR_IR, 300, 15, true);
decode_results resultado_ir;

static int16_t janela[N];
static int32_t bruto[512];

// Estado do reconhecimento
static float fundo = 0;                  // estimativa do som de fundo
static uint32_t bloqueado_ate = 0;
static uint32_t ativo_ate = 0;           // 0 = dormindo (esperando "Controle")
static float pontos[EI_CLASSIFIER_LABEL_COUNT];
static int coletadas = 0;                // janelas com a fala inteira nesta fala
static int acompanhadas = 0;
static int fora = 0;
static int seq_classe = -1, seq_janelas = 0;
static float seq_pontos = 0;

// Estado da TV e da conferencia do MUTE
static bool tv_desligada = false;
static bool tv_muda_por_mim = false;
static uint32_t fundo_rapido_ate = 0;
static uint32_t medir_mudo_de = 0;
static int menor_trecho = 32767;
static int nivel_tv_antes = 0;
static bool conferindo = false;
static uint32_t conferir_de = 0, conferir_ate = 0;
static int cedo_min = 32767, cedo_max = 0;
static bool reenviou = false;

// ---------------------------------------------------------------------------
// Microfone
// ---------------------------------------------------------------------------
static bool iniciar_microfone() {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  cfg.sample_rate = EI_CLASSIFIER_FREQUENCY;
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

static int pegar_dados(size_t offset, size_t length, float *out_ptr) {
  numpy::int16_to_float(&janela[offset], out_ptr, length);
  return 0;
}

static int pico_trecho(int inicio, int n) {
  int p = 0;
  for (int i = inicio; i < inicio + n; i++) {
    int a = abs(janela[i]);
    if (a > p) p = a;
  }
  return p;
}

// Nivel da TV no ultimo segundo: o trecho de 125 ms mais baixo (a voz tem pausas, a TV nao).
static int nivel_minimo_janela() {
  int m = 32767;
  for (int t = 0; t + PASSO <= N; t += PASSO) {
    int p = pico_trecho(t, PASSO);
    if (p < m) m = p;
  }
  return m;
}

// A palavra esta inteira dentro da janela? O modelo foi treinado so com palavras
// inteiras e responde qualquer coisa, com confianca alta, a um pedaco de palavra.
static bool fala_inteira(int pico, int *duracao_ms) {
  const int QUADRO = EI_CLASSIFIER_FREQUENCY / 50;   // 20 ms
  const int total = N / QUADRO;
  int corte = (int)((long)pico * CORTE_PERCENTUAL / 100);
  if (corte < (int)(CORTE_SOBRE_FUNDO * fundo)) corte = (int)(CORTE_SOBRE_FUNDO * fundo);
  int primeiro = -1, ultimo = -1;
  for (int q = 0; q < total; q++) {
    if (pico_trecho(q * QUADRO, QUADRO) >= corte) {
      if (primeiro < 0) primeiro = q;
      ultimo = q;
    }
  }
  if (primeiro < 0) return false;
  *duracao_ms = (ultimo - primeiro + 1) * 20;
  int antes_ms = primeiro * 20;
  int depois_ms = (total - 1 - ultimo) * 20;
  return antes_ms >= SILENCIO_ANTES_MS && depois_ms >= SILENCIO_DEPOIS_MS
         && *duracao_ms >= DURACAO_MINIMA_MS;
}

// ---------------------------------------------------------------------------
// Infravermelho e acoes
// ---------------------------------------------------------------------------
static void led(uint8_t vermelho, uint8_t verde, uint8_t azul) {
  if (PINO_LED_RGB >= 0) neopixelWrite(PINO_LED_RGB, vermelho, verde, azul);
}

static bool eh_comando(const char *label) {
  return label[0] != '_' && strcasecmp(label, "desconhecido") != 0
         && strcasecmp(label, "noise") != 0 && strcasecmp(label, "ruido") != 0;
}

static bool enviado_pela_placa(uint64_t codigo) {
  uint32_t prefixo = (uint32_t)(codigo >> 16);
  return prefixo == PREFIXO_TV || prefixo == PREFIXO_RECEPTOR;
}

static void enviar(uint32_t codigo, int vezes = 1) {
  for (int i = 0; i < vezes; i++) {
    emissor.sendNEC(codigo, 32);
    delay(120);
  }
}

// Envia o infravermelho do comando. Devolve a descricao, ou NULL se nao ha acao.
static const char *executar(const char *label) {
  static bool receptor_ligado = false;
  static int entrada = 0;

  if (strcasecmp(label, "ligar") == 0) {
    enviar(TV_LIGAR);
    if (!RECEPTOR_NA_ENERGIA) return "TV ligar";
    if (!receptor_ligado) {
      delay(300);
      enviar(RX_ENERGIA);
      receptor_ligado = true;
    }
    return "TV ligar + receptor";
  }
  if (strcasecmp(label, "desligar") == 0) {
    enviar(TV_DESLIGAR);
    if (!RECEPTOR_NA_ENERGIA) return "TV desligar";
    if (receptor_ligado) {
      delay(300);
      enviar(RX_ENERGIA);
      receptor_ligado = false;
    }
    return "TV desligar + receptor";
  }
  if (strcasecmp(label, "aumentar") == 0)  { enviar(TV_VOL_MAIS, PASSOS_DE_VOLUME);  return "TV volume +"; }
  if (strcasecmp(label, "diminuir") == 0)  { enviar(TV_VOL_MENOS, PASSOS_DE_VOLUME); return "TV volume -"; }
  if (strcasecmp(label, "silencio") == 0)  { enviar(TV_MUDO);        return "TV mudo"; }
  if (strcasecmp(label, "proximo") == 0)   { enviar(RX_CANAL_MAIS);  return "receptor canal +"; }
  if (strcasecmp(label, "voltar") == 0)    { enviar(RX_CANAL_MENOS); return "receptor canal -"; }
  if (strcasecmp(label, "confirmar") == 0) { enviar(RX_OK);          return "receptor OK"; }
  if (strcasecmp(label, "mudar") == 0 && MUDAR_ATIVO) {
    entrada = (entrada + 1) % 3;
    enviar(TV_HDMI[entrada]);
    return entrada == 0 ? "TV HDMI 1" : entrada == 1 ? "TV HDMI 2" : "TV HDMI 3";
  }
  return NULL;
}

// ---------------------------------------------------------------------------
// Modo de teste com gabarito
// ---------------------------------------------------------------------------
static const char *TESTE_PALAVRAS[] = {"Ligar", "Desligar", "Aumentar", "Diminuir", "Proximo",
                                       "Voltar", "Mudar", "Silencio", "Confirmar", "Controle"};
const int TESTE_N = sizeof(TESTE_PALAVRAS) / sizeof(TESTE_PALAVRAS[0]);
static uint8_t teste_ordem[TESTE_N * 10];
static uint8_t teste_matriz[TESTE_N][TESTE_N + 1];   // ultima coluna = nada reconhecido
static int teste_total = 0, teste_pos = -1;
static uint32_t teste_prazo = 0, teste_proximo_em = 0;
static bool modo_teste = MODO_TESTE;
static int teste_reps = TESTE_REPETICOES;
static bool teste_aguardando_fala = false, teste_acabou = false;

static void teste_relatorio() {
  Serial.println("\n===== RESULTADO DO TESTE =====");
  Serial.println("palavra,tentativas,certas,erradas,nada");
  int t_certas = 0, t_erradas = 0, t_nada = 0;
  for (int i = 0; i < TESTE_N; i++) {
    int certas = teste_matriz[i][i], nada = teste_matriz[i][TESTE_N], erradas = 0;
    for (int j = 0; j < TESTE_N; j++) {
      if (j != i) erradas += teste_matriz[i][j];
    }
    Serial.printf("%s,%d,%d,%d,%d\n", TESTE_PALAVRAS[i], certas + erradas + nada, certas, erradas, nada);
    t_certas += certas; t_erradas += erradas; t_nada += nada;
  }
  Serial.printf("TOTAL,%d,%d,%d,%d\n", t_certas + t_erradas + t_nada, t_certas, t_erradas, t_nada);
  Serial.println("\nMatriz de confusao (linha = pedido; coluna = reconhecido):");
  Serial.print("pedido");
  for (int j = 0; j < TESTE_N; j++) Serial.printf(",%s", TESTE_PALAVRAS[j]);
  Serial.println(",nada");
  for (int i = 0; i < TESTE_N; i++) {
    Serial.print(TESTE_PALAVRAS[i]);
    for (int j = 0; j <= TESTE_N; j++) Serial.printf(",%d", teste_matriz[i][j]);
    Serial.println();
  }
  Serial.println("===== FIM DO TESTE =====");
  modo_teste = false;
  Serial.println("Voltando ao uso normal (envie T pela serial para outro teste).");
}

static void teste_pedir_proxima() {
  teste_pos++;
  if (teste_pos >= teste_total) {
    teste_acabou = true;
    teste_aguardando_fala = false;
    teste_relatorio();
    return;
  }
  Serial.printf("\n[%d/%d] Fale agora: %s\n", teste_pos + 1, teste_total,
                TESTE_PALAVRAS[teste_ordem[teste_pos]]);
  teste_prazo = millis() + TESTE_TEMPO_MS;
  teste_aguardando_fala = true;
  led(0, 40, 0);
}

static void teste_iniciar() {
  int reps = teste_reps < 1 ? 1 : (teste_reps > 10 ? 10 : teste_reps);
  memset(teste_matriz, 0, sizeof(teste_matriz));
  teste_pos = -1;
  teste_acabou = false;
  teste_aguardando_fala = false;
  modo_teste = true;
  led(0, 0, 0);
  teste_total = TESTE_N * reps;
  for (int i = 0; i < teste_total; i++) teste_ordem[i] = i % TESTE_N;
  for (int i = teste_total - 1; i > 0; i--) {
    int j = esp_random() % (i + 1);
    uint8_t t = teste_ordem[i]; teste_ordem[i] = teste_ordem[j]; teste_ordem[j] = t;
  }
  Serial.printf("\nMODO DE TESTE: %d palavras, uma por vez. Espere o pedido e fale uma vez so.\n",
                teste_total);
  teste_proximo_em = millis() + 3000;
}

// reconhecido = NULL quando o tempo para falar acabou
static void teste_registrar(const char *reconhecido) {
  if (!teste_aguardando_fala) return;
  int alvo = teste_ordem[teste_pos], coluna = TESTE_N;
  if (reconhecido) {
    for (int j = 0; j < TESTE_N; j++) {
      if (strcasecmp(reconhecido, TESTE_PALAVRAS[j]) == 0) coluna = j;
    }
  }
  teste_matriz[alvo][coluna]++;
  Serial.printf("      pedido %s -> reconhecido %s  [%s]\n", TESTE_PALAVRAS[alvo],
                reconhecido ? reconhecido : "nada",
                coluna == alvo ? "CERTO" : (reconhecido ? "ERRADO" : "NAO OUVIU"));
  teste_aguardando_fala = false;
  teste_proximo_em = millis() + 1500;
  led(0, 0, 0);
}

static void teste_tique() {
  if (teste_acabou) return;
  if (teste_aguardando_fala) {
    if (millis() >= teste_prazo) teste_registrar(NULL);
  } else if (teste_proximo_em && millis() >= teste_proximo_em) {
    teste_proximo_em = 0;
    teste_pedir_proxima();
  }
}

// ---------------------------------------------------------------------------
// Ativacao e MUTE da TV
// ---------------------------------------------------------------------------

// Espera o controlinho parar de repetir o sinal: um MUTE enviado por cima se perde.
static void esperar_controle_parar() {
  uint32_t inicio = millis(), ultimo = millis();
  while (millis() - ultimo < IR_LIVRE_MS && millis() - inicio < 1500) {
    if (receptor_ir.decode(&resultado_ir)) {
      if (!enviado_pela_placa(resultado_ir.value)) ultimo = millis();
      receptor_ir.resume();
    }
    delay(5);
  }
}

// O MUTE da TV so alterna o estado. Se ele nao chegou, mandar outro para
// "devolver o som" deixaria a TV muda; por isso o microfone confere antes.
static void devolver_som(const char *motivo) {
  if (!tv_muda_por_mim) return;
  tv_muda_por_mim = false;
  bool mediu = menor_trecho < 32767;
  if (VERIFICAR_MUDO && mediu && nivel_tv_antes >= NIVEL_TV_MINIMO
      && menor_trecho >= FATOR_SEM_MUDO * nivel_tv_antes) {
    Serial.printf("    MUDO NAO TINHA PEGADO (mais baixo %d, TV antes %d): nada enviado (%s). "
                  "Confira o LED.\n", menor_trecho, nivel_tv_antes, motivo);
    return;
  }
  enviar(TV_MUDO);
  Serial.printf("    som da TV devolvido (%s; mais baixo %d, TV antes %d)\n", motivo,
                mediu ? menor_trecho : -1, nivel_tv_antes);
}

static void ativar() {
  ativo_ate = millis() + TEMPO_ATIVO_MS;
  led(0, 40, 0);
  bloqueado_ate = millis() + PAUSA_ATIVACAO_MS;
  bool emudecer = SILENCIAR_AO_ATIVAR && !tv_muda_por_mim && !tv_desligada
                  && (!SILENCIAR_SO_COM_RUIDO || fundo >= FUNDO_SILENCIAR);
  if (!emudecer) return;

  nivel_tv_antes = nivel_minimo_janela();
  enviar(TV_MUDO);
  tv_muda_por_mim = true;
  fundo_rapido_ate = millis() + 2500;
  bloqueado_ate = millis() + ESPERA_MUDO_MS;
  medir_mudo_de = millis() + ESPERA_MUDO_MS;
  menor_trecho = 32767;
  conferindo = true;
  conferir_de = millis() + CONFERIR_DE_MS;
  conferir_ate = millis() + CONFERIR_ATE_MS;
  cedo_min = 32767; cedo_max = 0; reenviou = false;
  Serial.printf("    TV silenciada para ouvir o comando (TV antes %d, fundo %d)\n",
                nivel_tv_antes, (int)fundo);
}

// Controlinho ou botao: dormindo, ativa; escutando, cancela e devolve o som.
static void apertou_botao(const char *origem) {
  static uint32_t ultimo = 0;
  if (ultimo != 0 && millis() - ultimo < INTERVALO_BOTAO_MS) return;
  if (ativo_ate == 0) led(0, 40, 0);
  esperar_controle_parar();
  ultimo = millis();
  if (ativo_ate != 0) {
    Serial.printf(">>> CANCELADO por %s\n", origem);
    ativo_ate = 0;
    led(0, 0, 0);
    devolver_som("cancelado");
    bloqueado_ate = millis() + PAUSA_MS;
    return;
  }
  Serial.printf(">>> ATIVADO por %s: fale o comando\n", origem);
  ativar();
}

// Executa (ou registra, no modo de teste) um comando reconhecido.
static void aplicar_decisao(const char *nome, float pts, int janelas, const char *detalhe,
                            bool via_ruido) {
  const char *via = via_ruido ? "; via ruido" : "";
  if (modo_teste) {
    Serial.printf(">>> COMANDO: %s (pontos %.2f em %d janelas%s%s)\n", nome, pts, janelas,
                  detalhe, via);
    teste_registrar(nome);
    bloqueado_ate = millis() + PAUSA_MS;
    return;
  }
  if (USAR_ATIVACAO && strcasecmp(nome, PALAVRA_ATIVACAO) == 0) {
    Serial.printf(">>> ATIVADO por %s (pontos %.2f em %d janelas%s): fale o comando\n",
                  nome, pts, janelas, via);
    ativar();
    return;
  }
  if (USAR_ATIVACAO && ativo_ate == 0) {
    Serial.printf("    %s ignorado (pontos %.2f%s): diga \"Controle\" antes\n", nome, pts, via);
    bloqueado_ate = millis() + PAUSA_DESCARTE_MS;
    return;
  }

  led(0, 0, 40);
  if (tv_muda_por_mim) {
    if (strcasecmp(nome, "silencio") == 0) {
      tv_muda_por_mim = false;   // a TV ja esta muda: nao envia nada
      Serial.println(">>> COMANDO: Silencio -> TV ja estava muda, fica assim");
      ativo_ate = 0;
      led(0, 0, 0);
      bloqueado_ate = millis() + PAUSA_MS;
      return;
    }
    devolver_som("antes do comando");   // a TV guarda o MUTE ao desligar
    delay(300);
  }
  if (strcasecmp(nome, "desligar") == 0) tv_desligada = true;
  if (strcasecmp(nome, "ligar") == 0) tv_desligada = false;
  const char *acao = executar(nome);
  Serial.printf(">>> COMANDO: %s (pontos %.2f em %d janelas%s) -> %s\n", nome, pts, janelas,
                via, acao ? acao : "sem acao");
  if (USAR_ATIVACAO && MANTER_ATIVO && !(via_ruido && FECHAR_APOS_COMANDO_RUIDOSO)) {
    ativo_ate = millis() + TEMPO_ATIVO_MS;
    led(0, 40, 0);
  } else {
    ativo_ate = 0;
    led(0, 0, 0);
  }
  bloqueado_ate = millis() + PAUSA_MS;
}

// ---------------------------------------------------------------------------
// Entradas: serial, controlinho, botoes
// ---------------------------------------------------------------------------

// "T" ou "T5" (5 repeticoes por palavra) inicia um teste com gabarito
static void ler_serial() {
  if (!Serial.available()) return;
  char c = Serial.read();
  if (c != 'T' && c != 't') return;
  delay(5);
  if (Serial.available() && isdigit(Serial.peek())) teste_reps = Serial.parseInt();
  while (Serial.available()) Serial.read();
  teste_iniciar();
}

static void ler_controle_ir() {
  if (!ATIVAR_POR_IR || !receptor_ir.decode(&resultado_ir)) return;
  uint64_t v = resultado_ir.value;
  if (resultado_ir.decode_type == NEC && !resultado_ir.repeat && !enviado_pela_placa(v)) {
    Serial.printf("    IR recebido: 0x%s\n", uint64ToString(v, 16).c_str());
    if (v == CODIGO_BOTAO_IR && !modo_teste) apertou_botao("controle");
  }
  receptor_ir.resume();
}

static void ler_botoes() {
  static bool antes[N_BOTOES] = {false};
  if (!ATIVAR_POR_BOOT || modo_teste) return;
  for (int i = 0; i < N_BOTOES; i++) {
    bool apertado = digitalRead(PINOS_BOTAO[i]) == LOW;
    if (apertado && !antes[i]) apertou_botao(PINOS_BOTAO[i] == 0 ? "BOOT" : "botao externo");
    antes[i] = apertado;
  }
}

static void verificar_tempo_ativo() {
  if (ativo_ate == 0 || millis() < ativo_ate) return;
  ativo_ate = 0;
  led(0, 0, 0);
  Serial.println("    tempo esgotado: aguardando \"Controle\" de novo");
  devolver_som("tempo esgotado");
}

// Depois do MUTE, guarda o trecho mais baixo e, logo no comeco (antes de a pessoa
// falar), reenvia o MUTE uma vez se o som nao caiu.
static void acompanhar_mudo() {
  if (!tv_muda_por_mim) return;
  int p = pico_trecho(N - PASSO, PASSO);
  if (millis() >= medir_mudo_de && p < menor_trecho) menor_trecho = p;

  if (!conferindo || millis() < conferir_de) return;
  if (p < cedo_min) cedo_min = p;
  if (p > cedo_max) cedo_max = p;
  if (millis() < conferir_ate) return;

  conferindo = false;
  bool nao_caiu = cedo_min >= FATOR_SEM_MUDO * nivel_tv_antes;
  bool teve_fala = cedo_max > FATOR_TEVE_FALA * nivel_tv_antes;
  if (VERIFICAR_MUDO && nivel_tv_antes >= NIVEL_TV_MINIMO && nao_caiu && !teve_fala && !reenviou) {
    Serial.printf("    MUDO NAO PEGOU (mais baixo %d, TV antes %d): mandando de novo\n",
                  cedo_min, nivel_tv_antes);
    esperar_controle_parar();
    enviar(TV_MUDO);
    reenviou = true;
    menor_trecho = 32767;
    medir_mudo_de = millis() + ESPERA_MUDO_MS;
    if (ativo_ate != 0) ativo_ate += 1000;
  } else {
    Serial.printf("    conferencia: mais baixo %d, mais alto %d, TV antes %d (%s)\n",
                  cedo_min, cedo_max, nivel_tv_antes,
                  nivel_tv_antes < NIVEL_TV_MINIMO ? "TV baixa demais para medir"
                  : teve_fala ? "teve fala, confere no fim"
                  : nao_caiu ? "ja reenviado" : "mudo ok");
  }
}

// ---------------------------------------------------------------------------
// Decisao
// ---------------------------------------------------------------------------

// O fundo e atualizado so nas janelas que o modelo chama de ruido: depressa quando o
// nivel e parecido com o fundo, devagar quando e bem mais alto.
static void atualizar_fundo(const char *label, int pico) {
  if (fundo == 0) fundo = pico;
  if (label[0] != '_') return;
  float peso = pico < 3 * fundo ? 0.02f : 0.005f;
  if (millis() < fundo_rapido_ate && pico < fundo) peso = 0.3f;   // a TV acabou de calar
  fundo += (pico - fundo) * peso;
}

// Junta as janelas em que a palavra aparece inteira, soma a confianca de cada classe
// e decide quando um comando lidera ou quando a fala acaba. Devolve true se decidiu.
static bool decidir_fala_inteira(const ei_impulse_result_t &r, int melhor, bool inteira) {
  if (millis() < bloqueado_ate) {
    coletadas = 0;
    return false;
  }
  float confianca = r.classification[melhor].value;
  if (inteira) {
    if (coletadas == 0) {
      for (int i = 0; i < EI_CLASSIFIER_LABEL_COUNT; i++) pontos[i] = 0;
      acompanhadas = 0;
    }
    coletadas++;
    fora = 0;
    // a classe de ruido nao pontua: so quer dizer que ainda nao deu para ouvir
    if (confianca >= LIMIAR && r.classification[melhor].label[0] != '_') pontos[melhor] += confianca;
  }
  if (coletadas == 0) return false;

  acompanhadas++;
  if (!inteira) fora++;
  int cmd = -1, cmd2 = -1;
  float desconhecido = 0;
  for (int i = 0; i < EI_CLASSIFIER_LABEL_COUNT; i++) {
    const char *nome = r.classification[i].label;
    if (eh_comando(nome)) {
      if (cmd < 0 || pontos[i] > pontos[cmd]) { cmd2 = cmd; cmd = i; }
      else if (cmd2 < 0 || pontos[i] > pontos[cmd2]) cmd2 = i;
    } else if (nome[0] != '_') {
      desconhecido += pontos[i];
    }
  }
  float minimo = PONTOS_MINIMOS;
  if (cmd >= 0 && USAR_ATIVACAO && !modo_teste && ativo_ate == 0 && fundo >= FUNDO_RUIDOSO
      && strcasecmp(r.classification[cmd].label, PALAVRA_ATIVACAO) == 0) {
    minimo = PONTOS_ATIVACAO_RUIDOSO;
  }
  bool comando_claro = cmd >= 0 && pontos[cmd] >= minimo && pontos[cmd] > desconhecido;
  bool acabou = fora >= JANELAS_FORA || acompanhadas >= JANELAS_MAXIMO;
  if (!(coletadas >= JANELAS_DECISAO && comando_claro) && !acabou) return false;

  if (comando_claro) {
    char detalhe[80];
    snprintf(detalhe, sizeof(detalhe), "; segundo %s %.2f; desconhecido %.2f",
             cmd2 >= 0 ? r.classification[cmd2].label : "-",
             cmd2 >= 0 ? pontos[cmd2] : 0.0f, desconhecido);
    aplicar_decisao(r.classification[cmd].label, pontos[cmd], coletadas, detalhe, false);
  } else {
    Serial.printf("    fala descartada em %d janelas: melhor comando %s com %.2f, "
                  "desconhecido com %.2f\n", coletadas,
                  cmd >= 0 ? r.classification[cmd].label : "-",
                  cmd >= 0 ? pontos[cmd] : 0.0f, desconhecido);
    bloqueado_ate = millis() + PAUSA_DESCARTE_MS;
  }
  coletadas = 0;
  return true;
}

// Com fundo alto nao ha silencio em volta da palavra: a mesma classe em janelas
// seguidas, com confianca alta e nivel acima do fundo, tambem decide.
static bool decidir_no_ruido(const char *label, int melhor, float confianca, int pico) {
  bool ruidoso = USAR_MODO_RUIDOSO && fundo >= FUNDO_RUIDOSO;
  if (!ruidoso || millis() < bloqueado_ate || !eh_comando(label)
      || confianca < CONFIANCA_RUIDOSO || pico < NIVEL_RUIDOSO * fundo) {
    seq_classe = -1;
    seq_janelas = 0;
    return false;
  }
  if (melhor == seq_classe) {
    seq_janelas++;
    seq_pontos += confianca;
  } else {
    seq_classe = melhor;
    seq_janelas = 1;
    seq_pontos = confianca;
  }
  if (seq_janelas < JANELAS_RUIDOSO) return false;
  aplicar_decisao(label, seq_pontos, seq_janelas, "", true);
  coletadas = 0;
  seq_classe = -1;
  seq_janelas = 0;
  return true;
}

// ---------------------------------------------------------------------------
// Inicio
// ---------------------------------------------------------------------------
static void mostrar_configuracao() {
  Serial.println("Controle por voz com infravermelho");
  Serial.printf("Modelo: %d classes, janela de %d ms, %d Hz\n",
                EI_CLASSIFIER_LABEL_COUNT, N * 1000 / EI_CLASSIFIER_FREQUENCY,
                EI_CLASSIFIER_FREQUENCY);
#ifdef EI_CLASSIFIER_PROJECT_DEPLOY_VERSION
  Serial.printf("MODELO projeto=%d versao_deploy=%d\n", (int)EI_CLASSIFIER_PROJECT_ID,
                (int)EI_CLASSIFIER_PROJECT_DEPLOY_VERSION);
#endif
  Serial.print("CLASSES");
  for (int i = 0; i < EI_CLASSIFIER_LABEL_COUNT; i++) Serial.printf(" %s", ei_classifier_inferencing_categories[i]);
  Serial.println();
  Serial.printf("CONFIG firmware=v14.7 limiar=%.2f pontos_min=%.2f janelas_decisao=%d janelas_max=%d "
                "janelas_fora=%d corte=%d%% corte_fundo=%.1f fator_fundo=%.1f silencio_depois=%d "
                "silencio_antes=%d duracao_min=%d ganho_bits=%d ativacao=%d tempo_ativo=%lu "
                "manter_ativo=%d ruidoso=%d fundo_ruidoso=%d conf_ruidoso=%.2f janelas_ruidoso=%d "
                "nivel_ruidoso=%.1f fechar_ruidoso=%d silenciar=%d silenciar_so_ruido=%d "
                "fundo_silenciar=%d pontos_ativ_ruido=%.2f ativar_ir=%d botao_ir=0x%llX "
                "ativar_boot=%d verificar_mudo=%d receptor_energia=%d mudar=%d\n",
                LIMIAR, PONTOS_MINIMOS, JANELAS_DECISAO, JANELAS_MAXIMO,
                JANELAS_FORA, CORTE_PERCENTUAL, CORTE_SOBRE_FUNDO, FATOR_SOBRE_FUNDO,
                SILENCIO_DEPOIS_MS, SILENCIO_ANTES_MS, DURACAO_MINIMA_MS, GANHO_BITS,
                (int)USAR_ATIVACAO, (unsigned long)TEMPO_ATIVO_MS, (int)MANTER_ATIVO,
                (int)USAR_MODO_RUIDOSO, FUNDO_RUIDOSO, CONFIANCA_RUIDOSO,
                JANELAS_RUIDOSO, NIVEL_RUIDOSO, (int)FECHAR_APOS_COMANDO_RUIDOSO,
                (int)SILENCIAR_AO_ATIVAR, (int)SILENCIAR_SO_COM_RUIDO, FUNDO_SILENCIAR,
                PONTOS_ATIVACAO_RUIDOSO, (int)ATIVAR_POR_IR,
                (unsigned long long)CODIGO_BOTAO_IR, (int)ATIVAR_POR_BOOT,
                (int)VERIFICAR_MUDO, (int)RECEPTOR_NA_ENERGIA, (int)MUDAR_ATIVO);
}

// Mede o tempo de MFCC + rede por janela, que precisa caber no passo de 125 ms.
static void medir_tempo() {
  signal_t sinal;
  sinal.total_length = N;
  sinal.get_data = &pegar_dados;
  uint32_t inicio = millis();
  int dsp = 0, rede = 0;
  for (int i = 0; i < 5; i++) {
    ei_impulse_result_t r = {0};
    run_classifier(&sinal, &r, false);
    dsp += r.timing.dsp;
    rede += r.timing.classification;
  }
  int total = (int)(millis() - inicio) / 5;
  int orcamento = PASSO * 1000 / EI_CLASSIFIER_FREQUENCY;
  Serial.printf("TEMPO por janela: mfcc %d ms + rede %d ms = %d ms (orcamento: %d ms)%s\n",
                dsp / 5, rede / 5, total, orcamento, total > orcamento ? "  ** LENTO DEMAIS **" : "");
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println();
  emissor.begin();
  led(0, 0, 0);
  if (ATIVAR_POR_IR) receptor_ir.enableIRIn();
  if (ATIVAR_POR_BOOT) {
    for (int p : PINOS_BOTAO) pinMode(p, INPUT_PULLUP);
  }
  mostrar_configuracao();

  if (!iniciar_microfone()) {
    Serial.println("ERRO: nao consegui iniciar o microfone (I2S).");
    while (true) delay(1000);
  }
  ler_audio(janela, N);   // descarta os primeiros 2 s: o microfone demora a estabilizar
  ler_audio(janela, N);
  medir_tempo();

  if (modo_teste) teste_iniciar();
  else Serial.println("Pronto. Fale um comando.");
}

// ---------------------------------------------------------------------------
// Laco principal: a cada 125 ms, uma janela nova de 1 s e uma inferencia
// ---------------------------------------------------------------------------
void loop() {
  static int contador = 0;

  ler_serial();
  if (modo_teste) teste_tique();
  ler_controle_ir();
  ler_botoes();
  verificar_tempo_ativo();

  memmove(janela, janela + PASSO, (N - PASSO) * sizeof(int16_t));
  ler_audio(janela + (N - PASSO), PASSO);
  acompanhar_mudo();

  signal_t sinal;
  sinal.total_length = N;
  sinal.get_data = &pegar_dados;
  ei_impulse_result_t r = {0};
  EI_IMPULSE_ERROR erro = run_classifier(&sinal, &r, false);
  if (erro != EI_IMPULSE_OK) {
    Serial.printf("ERRO no classificador: %d\n", (int)erro);
    delay(500);
    return;
  }

  int melhor = 0;
  for (int i = 1; i < EI_CLASSIFIER_LABEL_COUNT; i++) {
    if (r.classification[i].value > r.classification[melhor].value) melhor = i;
  }
  const char *label = r.classification[melhor].label;
  float confianca = r.classification[melhor].value;

  int pico = pico_trecho(0, N);
  atualizar_fundo(label, pico);

  int duracao_ms = 0;
  bool alto_o_bastante = pico >= FATOR_SOBRE_FUNDO * fundo;
  bool inteira = alto_o_bastante && fala_inteira(pico, &duracao_ms);
  bool decidiu = decidir_fala_inteira(r, melhor, inteira);
  if (!decidiu) decidiu = decidir_no_ruido(label, melhor, confianca, pico);
  else { seq_classe = -1; seq_janelas = 0; }

  if (!MOSTRAR_STATUS) return;
  bool viu_palavra = label[0] != '_' && confianca >= 0.50f;
  if (viu_palavra || inteira || decidiu || ++contador % 8 == 0) {
    Serial.printf("  nivel %5d (fundo %5d) | %-13s %.2f | ", pico, (int)fundo, label, confianca);
    if (inteira) Serial.printf("fala inteira, %d ms\n", duracao_ms);
    else Serial.println(alto_o_bastante ? "pedaco de fala" : "-");
  }
}
