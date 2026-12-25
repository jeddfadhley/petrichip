# miller: ISO/IEC 14443 Type A PCD transmitter (modified Miller) on PetriChip, feat-safe

## Claimed grade: pass

The net does all the signalling: the bit and half-bit timing, Miller X/Y/Z coding
with the "0 after 1 is Y" rule, S, E, the odd parity bit (it is worked out in the net
from the data bits, places EV/OD) and the gap between frames. The host only passes fields:
- short frame: the 7-bit value pushed into D1's TX FIFO (1 word, limit 5);
- standard frame: length mod 256 written to counter 2's reload register (COUNTER+2),
  then the n bytes into D0's TX FIFO (n+1 words, limit n+4). A 256-byte frame uses 0 as
  the reload: the byte counter wraps, so it counts 256 bytes.
- finish(): 0 words. The host otherwise only reads MARK and D_CFG, which costs no host words.

Sequencing on the host: send() first waits (by reading MARK) until the net's IDLE place
is marked, so the frame before has finished and its gap is over. At the end it waits
until the TX FIFO it used is empty, which means the frame has started and has already
copied the length out of the reload register. So a new length can never overwrite a
reload that has not been used yet. finish() waits for IDLE again.

## Resources (miller.pn)
- Places: 25 of 32 (IDLE ST SD NB SS E1 G1-G4, REQ V0 V1 VY, EV OD, P0 P1,
  BIT ZL ZH XW XL XH YW).
- Rows: 30 of 40. Delayed rows: 6 of 24 (the cell timing). 24 undelayed rows, so 8 of
  them spill into timed slots 6-13 (manual 8.6). The only row whose correctness
  depends on priority is the idle filler `REQ IDLE -> VY IDLE`, which is pinned
  `@39`, the highest slot, so both `load` rows always beat it.
- Counters: 3 (n = 0 reload 8 data bits; s = 1 reload 7 short bits; m = 2 bytes, reload
  written by the host).
- Channels: 2 (D0 standard bytes, D1 short frame, both lsb). Pin: 8 (ENV), declared high.

## Design
- Timing: H = 236 clocks per half bit, so one bit is 472 clocks. That gives
  fc = 64/(236·20 ns) = 13.5593 MHz, 0.7 kHz below 13.56 MHz (the limit is ±7 kHz).
  Every cell is exactly 472 clocks, so nothing drifts. Pause length P = 126 clocks
  = 2.52 µs (the window is about 103-149 clocks).
- Encoder: one token goes round BIT → (ZL→ZH | XW→XL→XH | YW) → BIT, and every path
  takes exactly 472 clocks. The decision row fires one clock after BIT is marked. It
  consumes a value token (V0/V1/VY) and the previous-bit place P0/P1, and it issues REQ.
- Producer: REQ plus a phase place makes the next value token 1-2 clocks after a
  decision, so the value is ready about 470 clocks before it is needed. Its loads and
  shifts run in the background and never sit on the timing path.
- The encoder runs all the time. While idle it sends Y cells. A frame starts at a cell
  boundary when a byte is waiting. S is coded as a Z with prev = P0 (prev is always P0
  when idle).
- E is a logic 0 (Z or Y), then 4 Y (G1-G4) before IDLE can start the next S. The task
  needs E + 3 Y; I added one more Y as margin.

## pncheck (check_text, feat-safe)
states 98235, dead markings 0, pin waits 7690. Every check PASSES: 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock freedom, and
home `{IDLE REQ EV P0 BIT}` is reachable from every state.

## How I checked the waveform
`check_trace.py` (in this folder) is a decoder I wrote from TASK.md only. It finds every
pause on pin 8 and checks:
- each pause length against 28/fc..40.5/fc ±1 clock;
- frame splitting;
- that one fc in 13.56 MHz ±7 kHz puts every pause on the n·64/fc grid from S, within
  ±1 clock;
- Z/X/Y cell decoding, with "Z after X" flagged as an error;
- E detection;
- the gaps (4 or 4.5 bits after the last pause, 2 bits before the first S);
- that the line ends high;
- the decoded bits, parity included, against the messages.

Test runs with `kit/run_handin.py --preset feat-safe`:
- 23 messages: short 0x26, 0x00, 0x7F, 0x52 and random; 1-byte 0x00 and 0xFF; a
  256-byte frame; runs of 0x00 and 0xFF; random 1-20 byte frames. Result: OK, host rule
  OK, every pause exactly 126 clocks, every pause start a multiple of 236 clocks after S.
- 3 messages on `--core plain` (model.py itself): OK.
- Negative tests: moving one pause by 2 clocks gives "no fc fits"; changing one data bit
  in the expected messages gives a mismatch. So the checker does catch errors.

## Hard, missing or unclear in the manual; decisions
- §7 / §6: there is no way to move a data byte into a counter, so a frame length has to
  come through the host's COUNTER reload write. The manual does not say how to keep such
  a write from racing a reload that is still pending (§7.2 only warns about `empty`). I
  decided the host waits by reading MARK, which assumes reads are free in host words.
- §8.6 is clear, but easy to trip over: with more than 16 undelayed rows, source order
  no longer gives priority. I pinned the one row that depends on priority with `@39`.
- §5.3 / bench: pins 9-14 go low when the net loads (PIN_OUT is written whole). Only
  pin 8 is judged, so I left them.
- Unsure: whether the judge's "at least two Y" gap is measured with the fitted fc or the
  nominal one. I give one extra Y, so it holds either way.
- Unsure: how the judge treats a frame whose host bytes arrive late. The 4-byte FIFO is
  refilled by bench.send(), about 200 clocks per byte against 4248 clocks per byte on the
  wire, so it never starved in my tests.
