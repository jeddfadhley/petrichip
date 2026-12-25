# stepper_motor (STEP/DIR) on PetriChip feat-safe: notes

## Claimed grade: pass

The net makes every STEP and DIR edge and all of their timing. The host does no
protocol work. For each move n it writes 2 words (the limit is 6):

1. The reload register of counter `L<k mod 4>` gets `|n| & 0xFF`, the low
   8 bits of the magnitude. k is the message number.
2. D0_FIFO gets one byte: bit 0 is the sign (1 = positive), bits 1-2 are
   `|n| >> 8`, the high 2 bits of the magnitude.

That is the message's 11 bits (sign plus 10-bit magnitude), split into fields.
The net does everything else:
- It sets DIR from bit 0.
- It turns the high bits into a count J of 256-step blocks: `inc J` once for
  bit 1 and twice for bit 2.
- It sends `lo` pulses counted by L, then J blocks of 256 pulses counted by K.
  K is a do-while loop that runs from 0 through 255 back to 0.

finish() writes nothing. It only reads (free) until the FIFO is empty and the
net is idle.

## Resources (`stepper.pn`)

| Item | Used | Of |
|---|---|---|
| Places | 19 (IDLE, R0-R3, Q0-Q3, H0-H3, LO1, HI1, BL, BW, HI2, LO2) | 32 |
| Rows | 25 | 40 |
| Delayed rows | 7 | 24 |
| Counters | 6 (L0-L3 low byte, J blocks, K inside a block) | 8 |
| Channels | 1 (D0, lsb, TX only) | 4 |

- Pins: STEP = 8 (uo_out[0]), DIR = 9 (uo_out[1]). Both start low after a
  plain reset, so STEP idles low.
- Timing at 50 MHz:
  - STEP high: 125 clocks (2.5 us).
  - STEP low before each rise: 125 clocks or more. It is 129 or more when a
    move starts.
  - Rise to rise: 250 clocks or more (4 us, so 200 kHz at most).
- DIR changes only at the start of a move, 4 clocks after the last fall. That
  is 129 clocks after the previous rise and at least 127 clocks before the
  next rise. The judge's limit is 33 clocks each way.
- The ring token R0-R3, carried as Q0-Q3 during a move, picks which of the
  4 reload registers a move uses. So the host can queue up to 4 moves (the
  FIFO depth) without reading back between them. Before it writes register
  k mod 4, the host makes sure byte k-4 has left the FIFO. It knows this from
  its own count or from a free D0_CFG read: TX empty, or not full (at most
  3 bytes waiting). The net takes the reload in the same row that pops the
  byte, so a register is never overwritten before it is used.

## pncheck (`check_text`, feat-safe)

The search found 6216 states, 0 dead markings and 16 pin waits (idle, waiting
for a byte). Every check passed:
- 1-safety
- pin-driver exclusion
- counter-action exclusion
- channel-action exclusion
- the mutex {R0 Q0} {R1 Q1} {R2 Q2} {R3 Q3}
- deadlock freedom
- home {IDLE R0}

## How I checked the waveform

I wrote `check_trace.py` from TASK.md. It reads the `run_handin.py --trace`
output and checks, at every pulse:
- STEP high >= 95 clocks, low >= 95, rise to rise >= 200
- no DIR change within 33 clocks (650 ns, rounded up) before or after a rise,
  and none while STEP is high
- STEP low at the start and at the end
- the number of rises equals the sum of |n|, with DIR at each rise equal to
  the sign of its move (the final position is the running sum)

I ran six message sets through `kit/run_handin.py --preset feat-safe` on the
fast core:
- edge cases: ±1, ±255, ±256, -257, 257, ±511, ±512, ±768, ±1023, 2, -3, and
  direction changes on every message
- 60 random mixed moves, about half of them 1-4 steps
- 60 single steps
- 40 random moves
- a mixed set of 20 moves
- one short set (3, -2, 257, -1)

Every set passed my checker, and the host-word rule was OK on all of them
(2 writes per send, 0 in finish). The short set gave an identical trace on
`--core plain` (`model.py`). Pins 10-14 stay low throughout.

**Speed.** For random moves the run takes about half the time it would take
at 100 kHz.

**Risk.** For a stream made only of 1-step moves, the host is the bottleneck:
2 SPI writes take about 408 clocks, plus an occasional read, so about 470
clocks per message against 500 at 100 kHz. If the judge also counts the
roughly 50,000-clock net load against the 2.5x limit, a long run of only
single steps would sit near that limit: 60 single steps took 78,220 clocks
against 75,000. I could not get below 2 host words per message (8-bit
registers, 11 payload bits), so I accept this risk.

## Hard, missing or unclear in the manual

- **Section 2 / 8.3.** "One counter action per row" means `inc J, inc J`
  cannot go in one row. I needed an extra hop place (H3).
- **Section 6.** The manual does not say that the host may change reload
  registers while the net runs, or when a written reload value is first seen
  by a `reload` action. I assumed a write lands at the next edge (9.5, "When a
  write lands") and designed so that no reload of that register can happen
  near the write anyway.
- **Section 9.1.** `symbols["counters"]` is a dict (name to index), not a list
  like `places`. The table in 9.1 does not say so.
- **Section 9.3.** pncheck explores counter values, but it does not say what
  values host-written reloads might take. It uses the file's reload of 0, so
  the lo-pulse loop (L != 0) is never explored with non-zero L. My safety
  argument for those rows is that they share the IN place LO1 and the guards
  `L == 0` / `L != 0` exclude each other. Running the model covered them.
- **Decided, unsure:**
  - 650 ns = 32.5 clocks; I checked against 33.
  - The 2.5x cutoff: I assumed it means the message time, maybe plus the load.
    I ran at 200 kHz (period 250 clocks), not 100 kHz, to leave margin for
    host overhead and still keep 50 clocks of headroom under the 250 kHz
    limit.
  - Byte layout: sign in bit 0, high bits in bits 1-2. I treat this as
    splitting the fields into a byte, not as line coding.
