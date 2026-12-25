# f08b — SWL-4 sender — notes

## Claimed grade: **pass**

The net (`swl4.pn`) produces every bit, every edge time, the framing, the
gap and the check byte (rotate-XOR, init 0xA5). The host per message writes
only the byte count B into counter 0's reload register (1 word) and the B
data bytes into D0_FIFO (1 word each): **B + 1 host words** (limit B + 4).
`finish()` writes nothing. The host computes nothing about the line. It only
does flow control, using free reads of counter 3, which the net counts up
once for each byte it takes from D0. That lets the host know how much room
the FIFO has, push bursts, and write the next length only after the net has
started the previous message.

## Resources (feat-safe)

| | used | limit |
|---|---|---|
| places | 29 | 32 |
| rows | 35 | 40 |
| delayed rows | 11 | 24 |
| counters | 4 (m: bytes, host reload; n: bit loop, 7; k: copy loop, 3; ld: bytes taken, inc) | 8 |
| channels | 3 (ch0 DIN msb bridge, input YB; ch1 SND msb; ch2 CHK msb, input XB) | 4 |
| pins | 0 STB, 1 D0, 2 D1, 3 D2 (judged); 4 XB, 5 YB (internal feedback, uio[4], uio[5]) | |

The rows fall into two threads:
* **Mover / check.** It loads a host byte from ch0, waits until SND's FIFO is
  empty, then pushes the byte (bridge) into ch1. Next it folds the byte into
  CHK bit by bit: first XB := c7 and a shift (rotate), then 8 times
  XB := c7, toggle XB if the data bit is 1, and shift CHK 3 clocks later
  (the pad loop-back delay, manual 4.7). After B bytes (counter m), it
  copies CHK into DIN through pin YB. In the same 8 shifts it refills CHK
  with 0xA5: XB toggles each step, plus one extra toggle in the middle,
  which gives 1,0,1,0,0,1,0,1. Then it pushes the check byte and marks
  place CKF. The same copy loop runs once at start-up to set CHK = 0xA5;
  the sender throws away the dummy byte it pushes.
* **Sender.** Two pulses per byte, msb first. Bit 7 goes into place WL
  (long), then come D2, D1, D0 on consecutive clocks with `data`+`shift`.
  Then STB rises, and falls after 40 or 80 clocks. The next byte is loaded
  at a fixed time in the low phase. CKF tells it that the byte is the check
  byte, and after that byte it lowers D0..D2 and waits for the gap.

Nominal timing as produced: data edges at r-31/r-30/r-29 (D2/D1/D0), widths
exactly 40/80, low time exactly 60. D0, D1 go back to 0 at f+30 and D2 at
f+31. The gap is 400, or longer when the host is late: the worst seen was
760, for 16 × 16-byte messages.

## pncheck (check_text, PRESETS["feat-safe"])

774,956 states, 0 dead markings. PASS: 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, deadlock freedom, home
{MN SI}. To make pncheck pass, I added two inhibitor arcs that the timed
behaviour never needs (`not CKF` on the check push, `not CK` on the check
load). Without them pncheck reports a false 1-safety alarm, because it
treats FIFO state as free.

## How I checked the waveform

* I wrote a strict receiver from TASK.md's 8 steps (`.tmp/check.py`). It
  runs the hand-in through `kit/blindkit.run`, the same path as
  run_handin.py with the host-word rule, and decodes from bench.cycles at
  the return of setup() to the end of the tail. It checks first/last
  sample, widths, low times, keep-out ±12, pulse count, check byte and the
  cut-off rule, and compares the result with the sent messages.
* 24 random sets of 8–16 messages (`.tmp/stress.py`), with lengths 1..16
  and mixes of all-short, all-long and random bytes. Also 16×16 zero bytes
  (the fastest drain, the worst case for host feeding), 16 one-byte
  messages, and alternating 1/16-byte messages. All decode exactly, with
  no errors and within the host-word limits.
* TASK.md's example [60,167] is reproduced edge for edge (relative times
  1200…1920), apart from the 1-clock spread of the data wires.
* run_handin.py: "host rule: OK". The `--core plain` trace (model.py) is
  byte-identical to the fast core.

## Hard / unclear / decided

* Manual §13 says "no checksums". I worked around it with a shift register
  plus a fed-back pin used as an XOR (data + toggle). The manual never
  says outright that `shift` on pins 0-7 reads back the chip's own drive
  (§4.7 only implies it), or that pull-ups exist (that is in
  petribench.py, not in the manual).
* §7.2/§7.3: there is no "FIFO full" guard and no "not empty" guard, so the
  bridge cannot get back-pressure. I used `SND empty` before each push
  (one byte in flight), which is enough.
* Host speed is the real limit: all-short bytes drain one byte per 200
  clocks, and a single SPI write is about 204 clocks. Bursts on the
  stream port (about 128 clocks per word) and the ld counter make it
  work. The manual says nothing about burst timing per word; I took it
  from petribench.py.
* Decided: the three data wires change on 3 consecutive clocks (−31, −30,
  −29), within the ±2 tolerance. A long host delay makes the gap longer
  than 800, which the receiver still accepts (only ≥ 250 matters). I
  never saw one above 760.
* Decided: B is passed through a counter reload register. I take it to be
  a message field (the length), not a computed value.
