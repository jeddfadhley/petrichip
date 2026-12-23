<!---
This file is used to generate your project datasheet. Stub: to be written once SPEC.md is settled.
-->

## How it works

PetriChip runs a pin protocol as a timed Petri net. A host loads the net over SPI;
the chip fires transitions on clock ticks and drives or samples pins as places mark.

## How to test

Host SPI mode 0 on CS_N = ui[4], SCK = ui[5], MOSI = ui[6], MISO = uo[7]; SCK at most clk / 8.
Details to follow.

## External hardware

None required. Any SPI host (for example the Tiny Tapeout demo board's RP2040).
