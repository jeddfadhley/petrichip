# PetriChip protocol net library

Format: `sw/petri/netfmt.md`. Tests: `sw/tests/test_nets.py` (each net on
the Python model against a reference peer written in the test, random
messages, exact clock checks) and `sw/tests/test_nets_four.py`. Run with
`cd sw && python3 -m pytest tests/test_nets*.py` (about 20 s).

## Budget per net

Every net in this table fits the finished chip (`feat-safe`: 32 places, 40 rows, 24 timed, 8 counters, 4 channels).

Counted by the assembler (`asm.assemble_full`), SPEC preset (four.pn: SPEC
with 4 channels). "4x2" = fits the 4x2 preset (16 places, 16 rows, 2
counters, 1 channel).

| Net | Places | Rows | Timed | Counters | Channels | Pins | 4x2 |
|---|---|---|---|---|---|---|---|
| `uart_tx.pn` | 3 | 4 | 3 | 1 | 1 | UTX 8 | yes |
| `uart_rx.pn` | 5 | 8 | 3 | 1 | 1 | URX 9 | yes |
| `spi_ctrl.pn` (mode 0) | 5 | 7 | 3 | 1 | 1 | SCK 10, MOSI 11, CS_N 12, MISO 15 | yes |
| `spi_dev.pn` (mode 0) | 4 | 10 | 0 | 1 | 1 | DMISO 2, DSCK 10, DMOSI 11, DCS_N 15 | yes |
| `i2c_ctrl.pn` (write, stretch, ACK) | 13 | 16 | 13 | 1 | 1 | SCL 0, SDA 1 | yes |
| `ws2812.pn` | 7 | 10 | 5 | 1 | 1 | DOUT 8 | yes |
| `onewire_reset.pn` | 8 | 6 | 3 | 0 | 0 | DQ 3 | yes |
| `two_senders.pn` | 7 | 8 | 6 | 2 | 2 | UTX 8 | no (2 channels) |
| `four.pn` (UART TX+RX, SPI, I2C) | 26 | 35 | 22 | 4 | 4 | all of the above | no |
| `i2c_timeout.pn` (I2C + stuck-bus timeout) | 14 | 21 | 17 | 1 (n = 1) | 1 (D1) | SCL 0, SDA 1 | no (21 rows, channel 1) |
| `modbus_rx.pn` (Modbus RTU receive) | 8 | 14 | 6 | 1 | 1 | URX 9, EOF 8 | yes |
| `bridge_uart_spi.pn` (`feat` preset: channel bridge) | 10 | 15 | 6 | 2 | 2 | URX 9, SCK 10, MOSI 11, CS_N 12 | no (bridge) |

`bridge_uart_spi.pn` needs the SPEC 1.5 channel bridge (`feat` preset); tests in
`sw/tests/test_features.py` (UART sender in, reference SPI device out, no host access).

`four.pn` on SPEC sizes: 26/32 places, 35/48 rows, 22/32 timed, 4/4
counters, but **4 channels** (SPEC has 2). Tested on SPEC + 4 channels and
on the `BIG` preset. The finished chip (`feat-safe`) has
4 channels, and the net fits it.

UART RX has 5 places and 8 rows: the stop check
needs its own place, since a timed row with an "RX high" guard would need
the line high for the whole wait, and a non-halting FRAME_ERR takes two
rows. I2C has 13 places and 16 rows: the `ERR -> ERR do load` row drains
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
| i2c_timeout | 48 | PASS | PASS | PASS | PASS | FAIL, intended | PASS |
| modbus_rx | 30 | PASS | PASS | PASS | PASS | FAIL, intended | PASS |
| four (4 ch) | 190,608 | PASS | PASS | PASS | PASS | FAIL, intended | |

Intended FAILs: `FRAME_ERR` (UART RX, Modbus), `ERR` and `TOUT` (I2C) are sticky tokens the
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
  released while CS_N is high. A byte is stored on the last SCK fall, or when
  CS_N rises first (tested in `sw/tests/test_spi_dev_ends.py`). Empty TX FIFO: the device echoes its last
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

## Wait timeouts

One token, two rows. From the place that waits, a guarded row takes the token
if the world moves and a timed row takes it if it does not:

    RISE -> LO         when SCL high after 2Q-1    # the target let go
    RISE -> IDLE TOUT  when SCL low  after TO-1    # it did not, for TO clocks

No timer block is used: the delay is the row's own age counter. One row waits
at most 65,536 clocks (1.31 ms at 50 MHz); chain places for longer.
Tests: `sw/tests/test_timeouts.py`, on the Python model.

- **I2C stuck bus** (`i2c_timeout.pn`, TO = 50,000 = 1 ms): TOUT is marked
  exactly TO clocks after the controller releases SCL, if SCL stays low. SCL
  may be held TO - 3 clocks past the release (legal stretching); TO - 2 is a
  timeout. SDA held low on an idle bus: TOUT TO + 1 clocks after it falls.
  Both lines are released and the queue is drained until the host clears TOUT.
  pncheck shows that TOUT is never marked while the controller drives the bus.
  Limits: TO is a choice. The I2C specification sets no limit, so a legal target
  that stretches for longer is reported as stuck. SMBus's 25 ms needs a slower clock or a counter; the net reports a
  stuck bus but does not send the nine recovery clocks, so if a target still
  holds SDA after TOUT is cleared, TOUT comes back.
- **Modbus RTU gap** (`modbus_rx.pn`, 8N2, 11-bit characters): the standard allows
  pauses of 1.5 characters inside a frame and asks for 3.5 between frames. Above
  19,200 baud it recommends 750 us and 1750 us. GAP lies in the middle: 2.5
  characters (`55*B/2`) up to 19,200 baud, and 1250 us (62,500) above it. The file
  is set for 115,200 baud. EOF toggles GAP + 4 clocks after the last character ends.
  A silence up to GAP + 1 clocks joins two characters into one frame, GAP + 2
  splits them. A glitch inside the gap restarts the count. Two places share the
  wait and hold 131,072 clocks, enough from 11,065 baud up at 50 MHz. 9600 needs a third.
  Limits: no parity bit (8E1), no CRC (the host does it). A pause of 1.5 to 2.5
  characters should void the frame, and the net accepts it.
  Tests at the legal limits, 2% either way: `sw/tests/test_legal_limits.py`.

## A net that is wrong on purpose

`broken/inhibitor_two_senders.pn` is `two_senders.pn` without the shared token.
Each sender only checks that the other is idle, so both can start on one clock.
`pncheck` rejects it and prints the path. To see that, from the root of the clone:

    cd sw
    python3 -m petri.pncheck ../nets/broken/inhibitor_two_senders.pn    # FAIL
    python3 -m petri.pncheck ../nets/two_senders.pn                     # PASS

Test: `sw/tests/test_broken_net.py`.

## Limits

- The I2C nets here only write. `demos/i2c_ctrl_rw.pn` adds reads and repeated
  START. No net shares the bus with a second controller.
- The I2C nets have no 50 ns spike filter, which Fast-mode asks for. Results with
  imperfect partners are in `notes/TOLERANCE.md`.
- The host must also empty the 4-byte receive FIFO in time. In a replay of 89
  recorded SPI signals, 36 were too fast for `spi_dev` or for the host. Bytes were
  lost, and the overrun flag was set in all 36 (`notes/OUTSIDE-DECODERS.md`).
- The host must keep FIFOs fed: WS2812 needs one byte per ~10 us; SPI
  holds CS_N low only while bytes are queued; I2C sends one transaction
  per run of queued bytes, so the host queues the next only after STOP.
