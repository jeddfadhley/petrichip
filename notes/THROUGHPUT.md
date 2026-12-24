# Throughput: what the host link sustains

**390,625 bytes a second is real, but only one way and without polling. Through the host library a steady stream runs at up to 130,000 bytes/s one way, or 61,000 each way at once. At the library's default 250 kHz the link is 25 times slower and cannot keep up with a 115,200 baud UART.**

Simulation only: the shipped Verilog (feat-safe) under Verilator at 50 MHz, with the host on the SPI pins. Each run moved 2,000 random bytes. To pass, every byte must be right, with no overrun and no gap. The predictions were committed first and are unchanged (`THROUGHPUT-PLAN.md`). The commits that show this order are in the development history, not in this repository. The plan also names a branch and a commit for the host library it used. Both belong to that history and cannot be looked up here. We left the plan as it was written.

A pair is last good / first bad.

| Case | Library, SCK 6.25 MHz | Own host code, SCK 6.25 MHz | Library, SCK 250 kHz | Host may stop for (library, 6.25 MHz) |
|---|---|---|---|---|
| Raw in, bytes/s | 252,424 | 390,625 | 10,097 | |
| Raw out, bytes/s | 132,979 / 134,409 | 390,625 | | |
| Raw both ways, each, bytes/s | 126,263 | 170,212 T | 5,051 | |
| `uart_tx`, Mbaud | 1.32 / 1.35 | 3.85 / 4.17 T | 0.0532 / 0.0538 | 337 us at 115,200 |
| `uart_rx`, Mbaud | 1.32 / 1.35 | 1.67 / 1.72 J | 0.0526 / 0.0532 | 336 us at 115,200 |
| `modbus_rx`, Mbaud | 1.43 / 1.47 | 1.79 / 1.85 J | 0.0585 / 0.0592 | 370 us at 115,200 |
| `spi_ctrl` both ways, MHz | 0.49 / 0.50 | 1.39 / 1.47 T | 0.0192 / 0.0196 | none at 3.1 MHz, 73 us at 0.25 |
| `spi_ctrl` send only, MHz | 1.04 / 1.09 | 3.13 / 3.57 T | | |
| `spi_dev` both ways, MHz | 0.48 / 0.49 | 0.74 / 0.76 J | 0.0192 / 0.0196 | 73 us at 0.25 MHz |
| `spi_dev` receive only, MHz | 1.04 / 1.06 | 1.32 / 1.35 J | | 53 us at 0.5 MHz |
| `i2c_ctrl`, MHz | 1.19 / 1.32 | 2.78 / 3.57 T | 0.0484 / 0.0491 | 352 us at 100 kHz |
| `ws2812`, MHz (LEDs use 0.8) | 1.06 / 1.09 | 2.94 / 3.13 T | fails at 0.8 | 30 us at 0.8 MHz |
| `gpib_talker`, bytes/s | 208,000 | 236,967 T | 10,097 | no limit: the bus waits |
| `four.pn`, five streams at one rate, each | | 40,300 / 41,700 bytes/s S | | |
| `four.pn`, UART 115,200, I2C 100 kHz | | SPI 0.52 / 0.57 MHz S | fails S | |

**Own host code.** T: bursts of up to 64 bytes on a timer, no polling. It needs the exact byte period, so it suits only nets that set their own pace. J: one frame reads the channel's flags and then its bytes. S: one `STATUS` read, then one byte for each channel with data or room, receivers first. The library reads a channel's flags before every move. All polling is counted.

**The limit** is the link and the 4-byte queues in every case except `gpib_talker` T, where it is the net's settling time. Through the library, a stream without gaps needs about 380 clocks a byte one way and 820 both ways.

**Fast SPI.** At its default 3.1 MHz, `spi_ctrl` cannot hold chip select through a long two-way transfer. `four.pn` with its own constants lost nothing at 6.25 MHz, but its SPI bytes went out in 12,703 separate frames.

**Predictions that missed.** All of these were too high. The plan counted 318 clocks a byte for the library and 253 for one joined frame. Without gaps the runs needed about 380 and 300 one way.

| Case | Predicted: library / joined | Measured, last good: library / joined |
|---|---|---|
| `uart_tx`, Mbaud | 1.56 / - | 1.32 / - |
| `uart_rx`, Mbaud | 1.56 / 1.92 | 1.32 / 1.67 |
| `modbus_rx`, Mbaud | 1.7 / 2.17 | 1.43 / 1.79 |
| `spi_ctrl` both ways, MHz | 0.63 / - | 0.49 / - |
| `spi_dev` both ways, MHz | 0.63 / 1.0 | 0.48 / 0.74 |
| `spi_dev` receive only, MHz | 1.25 / 1.56 | 1.04 / 1.32 |
| `i2c_ctrl`, MHz | 1.3 / - | 1.19 / - |
| `ws2812`, MHz | 1.25 / - | 1.06 / - |

The pauses the host may take were 3 to 6 us shorter than predicted. The raw figures (128, 198 and 294 clocks a byte), the timed limits of `uart_tx`, `spi_ctrl` and `i2c_ctrl`, the `four.pn` limit and the failures at 250 kHz came out as predicted. The raw run with bursts of 8 was not made.

**Controls.** All three failed, as they must: 2,000 bytes sent to `uart_tx` in one burst (63 came out, and the chip set no flag), a UART faster than the link, and one wrong bit.

**Limits.** No board and no chip. The host's own computing costs nothing here, so a real microcontroller will be slower. Partners are ideal: no line delay and no clock error. Edges are one step of a constant apart, from one to three starting phases. Pauses came about 90 times a run, at random moments. The table was measured with an earlier version of `host/petrichip.py`. With the version here, 120 of its runs (the controls, `uart_tx`, `uart_rx` and `ws2812`, and `uart_tx`, `i2c_ctrl` and `ws2812` at 250 kHz) were repeated and every result is the same.

Rerun with `python3 scripts/throughput/sweep.py control|raw|nets|slow|four|busy`. Every run is a row in `evidence/throughput/runs.csv`.
