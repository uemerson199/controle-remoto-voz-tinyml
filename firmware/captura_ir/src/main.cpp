// Captura codigos infravermelhos e imprime cada um como uma linha CSV.
// Aponte o controle original para o KY-022 e aperte os botoes.

#include <Arduino.h>
#include <IRremoteESP8266.h>
#include <IRrecv.h>
#include <IRutils.h>

const uint16_t PINO_RECEPTOR = 4;
const uint16_t TAMANHO_BUFFER = 1024;
const uint8_t TEMPO_FIM_MS = 50;        // silencio que marca o fim de um codigo

IRrecv receptor(PINO_RECEPTOR, TAMANHO_BUFFER, TEMPO_FIM_MS, true);
decode_results resultado;
int contador = 0;

void setup() {
  Serial.begin(115200);
  delay(1500);
  receptor.setUnknownThreshold(12);     // ignora pulsos curtos de luz ambiente
  receptor.enableIRIn();
  Serial.println();
  Serial.println("n,aparelho,botao,protocolo,bits,codigo,endereco,comando,tempos_us");
}

void loop() {
  if (!receptor.decode(&resultado)) return;

  if (!resultado.repeat) {              // botao segurado gera repeticoes
    contador++;
    Serial.printf("%d,,,%s,%d,0x%s,0x%X,0x%X,\"", contador,
                  typeToString(resultado.decode_type).c_str(), resultado.bits,
                  uint64ToString(resultado.value, 16).c_str(),
                  (unsigned)resultado.address, (unsigned)resultado.command);
    // tempos brutos (marca, espaco, ...) para reenviar mesmo um protocolo desconhecido
    for (uint16_t i = 1; i < resultado.rawlen; i++) {
      if (i > 1) Serial.print(' ');
      Serial.print((uint32_t)resultado.rawbuf[i] * kRawTick);
    }
    Serial.println(resultado.overflow ? "\",INCOMPLETO" : "\"");
  }
  receptor.resume();
}
