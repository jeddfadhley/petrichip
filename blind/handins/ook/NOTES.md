# ook — Oregon Scientific v3.0 transmitter on PetriChip (feat-safe)

## Claimed grade: **pass**

The net makes every part of the signal: the 24-bit preamble, the sync nibble,
the Manchester timing, the checksum (the sum of the nibbles mod 256, worked out
on the chip) and the gap of at least 10 ms between messages.
The host in `send()` writes:
- 1 word: counter `N`'s reload register = `len(msg["data"])`. The net adds the
  8 header nibbles itself (row `F -> F do inc N`, 8 times).
- 4 + ceil(n/2) words: the payload nibbles in send order, two per byte, the
  earlier nibble in the low 4 bits (D0 is an `lsb` channel). For odd n the
  last byte's high nibble is 0 and is never sent.

The total is 5 + ceil(n/2) words. The limit is ceil((32+4n)/8) + 4 = 8 + ceil(n/2).
`finish()` writes nothing. Before it writes, `send()` waits (with free reads of `MARK` and
`D0_CFG`) until the net is in `GAP` or `IDLE` and the FIFO is empty.

Judgment call: packing two nibbles per byte, in wire order, is "splitting the fields into
bytes", not protocol work. The host does no bit reversal, no coding, no timing
and no checksum. Each nibble goes in unchanged, and D0 sends it LSB first as
the protocol requires.

## Resources (`ook.pn`)
| | used | feat-safe |
|---|---|---|
| places | 28 | 32 |
| rows | 38 (slots 0-21, 24-39) | 40 |
| delayed rows | 12 (slots 0-11). 10 undelayed rows spill into timed slots 12-21 | 24 timed |
| counters | 7 (p, s, N, S, Q, c, g) | 8 |
| channels | 1 (D0, lsb, TX only) | 4 |
| pins | 1: pin 8 (`uo_out[0]`), push-pull, starts low | |

Pins 8-14 start low (no `reset(start_high=True)`), and the net declares TX `low`.

## How the net works
- **Bit grid.** `Y` means the first half-cell is running and `X` the second. `Y -> X after H-1 do TX toggle`
  is the one mid-cell row. Each start row (`X -> Y after H-1`) sets the
  first-half level: `high` for preamble bits, no pin action for sync bits
  (the cell boundary inside 0,1,0,1 has no edge), `data D0` for payload bits,
  and `high`/`low` from the parity place `PAR` for checksum bits. H = 24414 clocks
  (the true value is 24414.0625, an error of 2.6 ppm).
- **Payload ring** `Q0..Q3` tracks the bit position in the nibble. Each payload bit's
  `BIT` token is handled one clock after the start row. The row tests the D0
  end bit (the bit just put on the wire), shifts D0 and adds the weight 1/2/4/8 into counter S:
  the entry row does one `inc`, then a self-loop `E -> E do inc S` runs for 1/3/7
  more clocks, ended by the delayed rows `E Wk -> RDY after 1/3/7`. These must take the lower
  slots, and they do (delayed rows sit in slots 5-7, the self-loop in slot 36).
  At the end of position 3, `N` is decremented. `HA`/`HB` mark which half of the byte
  is running, and the next byte is loaded after the second nibble. When `N == 0` the checksum
  starts. The counter is 8 bits, so S is the sum mod 256 automatically.
- **Checksum bits.** `HAL..MV` halve S into Q, record the parity in `PAR`, then move Q
  back into S (about 1,000 clocks at most, well inside a half-cell). Each checksum
  start row sends one parity bit and starts the next halving. That gives the bits LSB
  first, which is low nibble first. After 9 halvings S = 0 for the next message.
- **End.** The row after the 8th checksum bit drives the line low at the end of the last
  cell. Then `GAP` waits 8 x 65,000 clocks (10.4 ms) and goes back to `IDLE`. `IDLE -> Y`
  fires when a byte is in the FIFO: it loads the byte and starts the first preamble bit.

## pncheck (`check_text(text, PRESETS["feat-safe"])`)
```
states 3357604, dead markings 0, pin waits 587271
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {IDLE Q0 HA}
```
The check uses the net's own reload value for N (1). On the chip the host writes 1..12.

## How I checked the waveform
`check.py` (in this folder) draws random messages and adds fixed ones: the
TASK.md example, an all-0xF message with n = 12, and an all-zero message with n = 1. It runs
`kit/run_handin.py ook ... --preset feat-safe --trace`, then decodes pin 8 from
the trace using TASK.md only:
- it splits the trace into messages at low gaps of more than 3 ms;
- it fits the half-cell grid by least squares;
- it checks the bit rate within 1024 Hz ±1 % and every edge within ±97.7 µs of the grid;
- it checks that no level lasts longer than one cell;
- it samples each half-cell, checks it is valid Manchester, and compares the bits with the
  expected 24×1, 0101, nibbles LSB first, and checksum low nibble then high nibble;
- it checks the line is low after the last cell and the gap is at least 10 ms.

Results: 4 seeds, 30 messages, n from 1 to 12, all bits correct. The rate was
1024.000 ± 0.002 Hz, the worst edge was 6 clocks off the fitted grid, and every gap
was 10.400 ms. The host rule was OK every time, with at most 11 words used where the limit was 14. One run (2 messages) used
`--core plain` (the Python model itself) and gave the same result. As a negative test
I swapped the two checksum nibbles in the expected bits, and the decoder flagged it.

Timing budget: a 12-nibble message takes 116 bits = 113 ms, plus the 10.4 ms gap.
That is about 6.2 M clocks, so about 16 longest messages fit in the 100 M clock limit. I cannot
make messages shorter. The gap is the minimum plus a 0.4 ms margin.

## What was hard, missing or unclear in the manual
- §13 says "no arithmetic … no checksums", yet the task needs a checksum. Building the
  sum (weighted incs) and getting its bits back out (halving with `== 0` tests)
  took most of the row budget. A short pattern in §11 for "read a counter out
  bit by bit" would help.
- §5.3/§9.5: `MARK` is two registers (places 0-15, 16-31). My place `GAP` is
  index 26, so the host must read both words. This is easy to miss.
- §8.6: it was unclear whether the spill order of undelayed rows into timed
  slots could put a self-loop below its stop row. It cannot (delayed rows take the lowest
  slots first), and I checked this in the assembler's slot list.
- §3.2: "A self-loop on another row does not disturb the wait". I relied on
  this for the `E`/`F` self-loops beside their delayed stop rows, and it held in the model.
- §9.5: whether a host write to a reload register in `send()` takes effect at the
  net's next `reload`. I assumed yes (§6), and it does. I write it only while the
  net is in GAP/IDLE, so it never meets a running message.

## Decided while unsure
- The nibble packing in the host (see above).
- The host writes `len(data)`, not the nibble count. The net adds the header's 8 nibbles.
- The gap is 10.4 ms, from the end of the last cell to the next first rising edge.
- The message starts when the first byte arrives, not when the reload register is written.
  The host writes the reload register before pushing the bytes.
