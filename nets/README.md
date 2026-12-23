# PetriChip protocol net library

Format: `sw/petri/netfmt.md`. Tests: `sw/tests/test_nets.py` (each net on
the Python model against a reference peer written in the test, random
messages, exact clock checks) and `sw/tests/test_nets_four.py`. Run with
`cd sw && python3 -m pytest tests/test_nets*.py` (about 20 s).

## Budget per net

Counted by the assembler (`asm.assemble_full`), SPEC preset (four.pn: SPEC
with 4 channels). "4x2" = fits the 4x2 preset (16 places, 16 rows, 2
counters, 1 channel).

| Net | Places | Rows | Timed | Counters | Channels | Pins | 4x2 |
|---|---|---|---|---|---|---|---|
| `uart_tx.pn` | 3 | 4 | 3 | 1 | 1 | UTX 8 | yes |
| `uart_rx.pn` | 5 | 8 | 3 | 1 | 1 | URX 9 | yes |
| `spi_ctrl.pn` (mode 0) | 5 | 7 | 3 | 1 | 1 | SCK 10, MOSI 11, CS_N 12, MISO 15 | yes |
| `spi_dev.pn` (mode 0) | 4 | 9 | 0 | 1 | 1 | DMISO 2, DSCK 10, DMOSI 11, DCS_N 15 | yes |
| `i2c_ctrl.pn` (write, stretch, ACK) | 13 | 16 | 13 | 1 | 1 | SCL 0, SDA 1 | yes |
| `ws2812.pn` | 7 | 10 | 5 | 1 | 1 | DOUT 8 | yes |
| `onewire_reset.pn` | 8 | 6 | 3 | 0 | 0 | DQ 3 | yes |
| `two_senders.pn` | 7 | 8 | 6 | 2 | 2 | UTX 8 | no (2 channels) |
| `four.pn` (UART TX+RX, SPI, I2C) | 26 | 35 | 22 | 4 | 4 | all of the above | no |
| `bridge_uart_spi.pn` (`feat` preset: channel bridge) | 10 | 15 | 6 | 2 | 2 | URX 9, SCK 10, MOSI 11, CS_N 12 | no (bridge) |

`bridge_uart_spi.pn` needs the SPEC 1.5 channel bridge (`feat` preset); tests in
`sw/tests/test_features.py` (UART sender in, reference SPI device out, no host access).

`four.pn` on SPEC sizes: 26/32 places, 35/48 rows, 22/32 timed, 4/4
counters, but **4 channels** (SPEC has 2). Tested on SPEC + 4 channels and
on the `BIG` preset. Final sizes come from lane G (`notes/AREA.md`, not yet
written); the net needs only `channels >= 4`.

Differences from SPEC section 2: UART RX is 5/8 (spec 4/6): the stop check
needs its own place, since a timed row with an "RX high" guard would need
the line high for the whole wait, and a non-halting FRAME_ERR takes two
rows. I2C is 13/16 (spec 13/15): an added `ERR -> ERR do load` row drains
the FIFO after a NACK so the next transaction starts clean.

## pncheck (all SPEC preset, complete search)

| Net | States | 1-safe | PINCLASH | Counter | Deadlock | Home | Mutex |
|---|---|---|---|---|---|---|---|
| uart_tx | 11 | PASS | PASS | PASS | PASS | PASS | |
| uart_rx | 24 | PASS | PASS | PASS | PASS | FAIL, intended | |
| spi_ctrl | 19 | PASS | PASS | PASS | PASS | PASS | |
| spi_dev | 26 | PASS | PASS | PASS | PASS | PASS | |
| i2c_ctrl | 38 | PASS | PASS | PASS | PASS | FAIL, intended | |
| ws2812 | 43 | PASS | PASS | PASS | PASS | PASS | |
| onewire_reset | 8 | PASS | PASS | PASS | FAIL, intended | FAIL, intended | |
| two_senders | 21 | PASS | PASS | PASS | PASS | PASS | PASS |
| four (4 ch) | 190,608 | PASS | PASS | PASS | PASS | FAIL, intended | |

Intended FAILs: `FRAME_ERR` (UART RX) and `ERR` (I2C) are sticky tokens the
host clears, so the initial marking is not a home state; 1-Wire is single
shot and ends in DONE + PRESENT/ABSENT (dead by design; the host re-arms
it). `test_pncheck` pins these verdicts.

## Timing, in clocks (all checked exactly by the tests)

Rule: a row with `after N` fires on its (N+1)th enabled clock; a hop into
such a row takes N+1 clocks; pin changes show the clock after firing; pin
guards read the input of two edges earlier (synchroniser). Constants at
50 MHz: B = 434 (115200 baud), H = 8 (SPI 3.1 MHz), Q = 125 (I2C 100 kHz).

- **UART TX**: every bit exactly B; back-to-back frames exactly 10B
  (STOP waits B-2 because the start hop adds two clocks).
- **UART RX**: data bit k sampled at fall + B/2 + kB exactly; stop bit one
  clock after its middle. Tested at +-2% baud error. A low pulse of up
  to B/2 clocks is rejected as a glitch; B/2 + 1 is taken as a start bit.
  Framing error: byte dropped, FRAME_ERR marked, reception continues.
- **SPI controller**: SCK high H, low H inside a byte, H + 2 between bytes;
  CS_N low to first rise H + 1; last fall to CS_N high 1; MOSI stable for
  the whole high time. H >= 4 (MISO passes the synchroniser).
- **SPI device**: MISO changes 3 clocks after the SCK fall it follows; the
  controller's half period must be >= 6 clocks (tested 6, 8, 12). MISO is
  released while CS_N is high. Empty TX FIFO: the device echoes its last
  received byte.
- **I2C**: SCL low 2Q (2Q + 1 before each byte's first bit: the reload
  hop), high 2Q + 2 measured from the moment the line really goes high, so
  stretching only lengthens the low phase (low = max(2Q, hold + 1)).
  START hold 2Q, STOP setup 2Q + 2, data moves Q after SCL falls. Tested
  with a target that stretches up to 4Q after every fall with p = 0.5 and
  NACKs addresses or random data bytes; Q = 125 run included.
- **WS2812**: 0 = 20 high / 43 low, 1 = 40 / 23 (63 clocks, 1.26 us; 64
  at byte boundaries); reset low >= 280 us (14000 clocks; tests use 2000).
- **1-Wire**: DQ low exactly 24000 clocks (480 us); presence sampled at
  release + 3498 clocks (70 us); DONE at 48001.
- **Two senders**: frames never overlap and never clash; with both FIFOs
  full, A sends everything first (lower row wins ties: no fairness, B can
  starve while A always has data).

## Limits

- No I2C reads, repeated START or multi-controller arbitration yet (spec:
  reads add about 3 places and 5 rows).
- The host must keep FIFOs fed: WS2812 needs one byte per ~10 us; SPI
  holds CS_N low only while bytes are queued; I2C sends one transaction
  per run of queued bytes, so the host queues the next only after STOP.
- Assembler quirk seen: a constant named like `T0H` failed to parse
  (`unknown constant 'T0'`), so WS2812 uses `HIGH0` etc. Reported to lane A.
