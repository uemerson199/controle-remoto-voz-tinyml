#pragma once

#include <stdint.h>

// Protocolo NEC, 32 bits, na ordem de bits da biblioteca IRremoteESP8266.

// Televisao AOC Roku TV (endereco 0xC7EA)
const uint32_t TV_LIGAR     = 0x57E36897;   // so liga (codigo discreto)
const uint32_t TV_DESLIGAR  = 0x57E318E7;   // so desliga (codigo discreto)
const uint32_t TV_VOL_MAIS  = 0x57E3F00F;
const uint32_t TV_VOL_MENOS = 0x57E308F7;
const uint32_t TV_MUDO      = 0x57E304FB;   // alterna entre mudo e com som
const uint32_t TV_HDMI[]    = {0x57E3847B, 0x57E344BB, 0x57E3C43B};

// Receptor / TV Box (endereco 0xEF06)
const uint32_t RX_ENERGIA     = 0x60F73BC4; // alterna entre ligado e desligado
const uint32_t RX_CANAL_MAIS  = 0x60F753AC;
const uint32_t RX_CANAL_MENOS = 0x60F74BB4;
const uint32_t RX_OK          = 0x60F7738C;

// Os 16 bits mais altos de tudo o que a propria placa envia
const uint32_t PREFIXO_TV = 0x57E3;
const uint32_t PREFIXO_RECEPTOR = 0x60F7;
