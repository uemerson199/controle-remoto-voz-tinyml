// Envia codigos infravermelhos de teste para a televisao.
// Abra o monitor serial e digite uma tecla do menu.

#include <Arduino.h>
#include <IRremoteESP8266.h>
#include <IRsend.h>

const uint16_t PINO_LED_IR = 18;
IRsend emissor(PINO_LED_IR);

struct Codigo {
  char tecla;
  const char *nome;
  uint32_t valor;
  bool capturado;   // true = copiado do controle original; false = candidato a testar
};

// Protocolo NEC, 32 bits. Os candidatos sao codigos publicados para televisores
// TCL com Roku TV, que usam o mesmo endereco da AOC.
const Codigo CODIGOS[] = {
  {'p', "Energia (alterna)",      0x57E3E817, true},
  {'+', "Volume +",               0x57E3F00F, true},
  {'-', "Volume -",               0x57E308F7, true},
  {'m', "Mudo",                   0x57E304FB, true},
  {'w', "Seta para cima",         0x57E39867, true},
  {'s', "Seta para baixo",        0x57E3CC33, true},
  {'a', "Seta para a esquerda",   0x57E37887, true},
  {'d', "Seta para a direita",    0x57E3B44B, true},
  {'o', "OK",                     0x57E354AB, true},
  {'1', "HDMI 1",                 0x57E3847B, false},
  {'2', "HDMI 2",                 0x57E344BB, false},
  {'3', "HDMI 3",                 0x57E3C43B, false},
  {'v', "AV",                     0x57E3A45B, false},
  {'t', "Antena",                 0x57E3D42B, false},
  {'L', "So ligar (variante A)",  0x57E316E9, false},
  {'l', "So ligar (variante B)",  0x57E36897, false},
  {'k', "So desligar",            0x57E318E7, false},
};
const int TOTAL = sizeof(CODIGOS) / sizeof(CODIGOS[0]);

void mostrar_menu() {
  Serial.println();
  Serial.println("Tecla  Funcao                    Codigo       Origem");
  for (int i = 0; i < TOTAL; i++) {
    Serial.printf("  %c    %-24s  0x%08X   %s\n", CODIGOS[i].tecla, CODIGOS[i].nome,
                  (unsigned)CODIGOS[i].valor, CODIGOS[i].capturado ? "capturado" : "candidato");
  }
  Serial.println("  ?    mostra este menu de novo");
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  emissor.begin();
  Serial.println("\nTeste de envio de IR. Aponte o LED para a TV e digite uma tecla.");
  mostrar_menu();
}

void loop() {
  if (!Serial.available()) return;
  char c = Serial.read();
  if (c == '\n' || c == '\r' || c == ' ') return;
  if (c == '?') {
    mostrar_menu();
    return;
  }
  for (int i = 0; i < TOTAL; i++) {
    if (CODIGOS[i].tecla == c) {
      emissor.sendNEC(CODIGOS[i].valor, 32);
      Serial.printf("Enviado: %s (0x%08X)\n", CODIGOS[i].nome, (unsigned)CODIGOS[i].valor);
      return;
    }
  }
  Serial.printf("Tecla '%c' nao esta no menu. Digite ? para ver as opcoes.\n", c);
}
