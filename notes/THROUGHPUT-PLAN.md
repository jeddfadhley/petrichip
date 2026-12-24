# Throughput: plan and predictions

Written before any measurement. Results go to `notes/THROUGHPUT.md`. This file is not edited afterwards.

## Set-up

`src/tt_um_petrichip.v` and `src/petrichip_core.v` (feat-safe) under Verilator, 50 MHz. The host acts only on `ui_in[4:6]` and `uo_out[7]`. Peers sit on the other pins. Each run moves at least 2,000 random bytes, from several starting phases, and every phase must pass.

Pass: every byte arrives in order, no overrun flag, no FRAME_ERR/ERR token, and no gap where a gap breaks the wire (listed per net). Last good = the fastest rate at which it and every slower rate tried pass.

One transaction of n words takes 19 + 32n half periods of SCK, the spacing the project's benches use: 76 + 128n clocks at clk/8, 25 times that at 250 kHz. So one word is 204 clocks and four are 588.

Hosts (none is charged any time for its own computing, so all results are upper bounds):

- **library**: `host/petrichip.py` as it is on branch `host-lib`, commit 29af2a09. It is not on this branch. It polls `D<k>_CFG` before every move: 4 bytes if the FIFO is empty (TX) or full (RX), else 1.
- **joined**: reads `D<k>_CFG` and goes on into `D<k>_FIFO` in the same frame, as many words as the flags allow.
- **timed**: no polling. Bursts of N bytes, one every N byte times. Possible only where the net's constants set the rate.
- **status** (four.pn): one `STATUS` read, then one byte for every channel that has data or room, receive first, then poll again.

## Predictions, in clocks per byte P at clk/8

From the poll's sample to the first byte's landing or pop: library 318, joined 253. A FIFO may change just after the sample, so P must be at least that. For 250 kHz multiply by 25.

| Case | Predicted limit | Set by |
|---|---|---|
| Raw in or out, one long burst | 128 (390,625 bytes/s) | link |
| Raw in, library | 198 (252,525 bytes/s) | link, polling |
| Raw both ways, bursts of 4 / of 8 | 294 / 275 (170,068 / 181,818 bytes/s each way) | link, FIFO depth |
| uart_tx (P = 10B) | library B = 32 (1.56 Mbaud); timed B = 13 (3.85 Mbaud) | polling; link |
| uart_rx (P = 10B) | library B = 32; joined B = 26 (1.92 Mbaud) | FIFO depth and polling |
| spi_ctrl both ways, CS held (P = 16H + 2) | library H = 40 (0.63 MHz); timed H = 18 (1.39 MHz) | polling; link |
| spi_ctrl send only | timed H = 8 (3.1 MHz) | link |
| spi_dev both ways (P = 16 half periods) | library 0.63 MHz; joined 1.0 MHz | polling |
| spi_dev receive only | library 1.25 MHz; joined 1.56 MHz | polling |
| i2c_ctrl (P = 36Q + 19) | library Q = 9 (1.3 MHz); timed Q = 4 | link, but the I2C standard's 1 MHz comes first |
| ws2812 (P = 8 bit times + 1) | 800 kHz works; library up to 1.25 MHz | the LED fixes the rate |
| modbus_rx (P = 11B) | library B = 29 (1.7 Mbaud); joined B = 23 | FIFO depth and polling |
| gpib_talker | never loses; about 218 clocks a byte at S = 100 | net (settling time) |
| four.pn, five streams at one common P | status P = 1,224 (UART 410 kbaud) | link |

At the library's default 250 kHz: UART 115,200 baud (P = 4,340), modbus at 115,200 and I2C at 100 kHz (P = 4,519) should **fail** in long transfers, because the poll alone needs P = 7,950. WS2812 fails by a factor of 15.

Host busy elsewhere, library at clk/8: 4P - 318. uart_tx and uart_rx at 115,200: 341 us. i2c_ctrl at 100 kHz: 355 us. ws2812: 34 us. modbus_rx: 376 us. spi_ctrl at its default H = 8 (P = 130): none, chip select rises at once. gpib_talker: no limit.

Control that must fail: a host that writes 2,000 bytes into uart_tx at 115,200 baud in one burst without polling. The chip drops what does not fit and sets no flag, so only the byte check can see it.
