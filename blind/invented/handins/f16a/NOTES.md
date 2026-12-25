# f16a: TESSERA-1 sender on PetriChip (feat-safe)

## Grade claimed

**Pass with host help: the host computes the CRC-12.** The host passes C, L and
the data bytes as they are, and also passes the 12-bit CRC as two bytes
(bits 11..8, then bits 7..0). The net makes everything else: the bit order
(MSB first, C and L nibbles), cutting the bits into prefix codewords, the
(H, G) cell timing, SYNC, END, the padding bit, the gap between frames and the
idle level. The CRC is the only thing computed on the host.

### Why the CRC is not in the net (does not fit: rows)

The manual says it in section 13: "no arithmetic ... no checksums". Doing a
CRC-12 in rows needs a 12-bit register with a shift and 7 conditional XORs on
every bit. I looked at these ways to do it:

- 12 places, or 24 places in dual rail, with parallel move rows: at least
  about 19 to 24 rows for the shift and the taps.
- A channel ring (an 8-bit shift register plus a 3-clock pin loop is 11
  cells) with the 12th bit in a place, and the taps put in by pass and invert
  rows. The taps then need a mask stream that keeps step with the bit labels.
  Labels move one cell per shift, so the mask cannot be a fixed ring (11 or
  14 cells against a 12-clock step). It has to be reloaded on every step
  through a bridged channel pair, plus a lap-wait sequencer.
- A Fibonacci form with a parity pin that toggles. It is the same ring and
  mask problem, at about 17 rows.

The encoder and bit provider take 31 rows. Every CRC design I sketched needs
at least about 15 more, against 9 left, and a fresh row set for the CRC
output phase on top. So I decided not to hand in a half-working on-chip CRC
and claim host help instead.

## Resources (feat-safe: 32 places, 40 rows, 24 timed, 8 counters, 4 channels)

| Item | Used |
|---|---|
| Places | 27 |
| Rows | 31 |
| Delayed rows | 4 (`SY -> L1 CLK`, `CLK -> CLK TICK`, `HE -> GAP`, `GAP -> IDLE`) |
| Counters | 2: `k` (counter 0, reload 4: bits left in a 4-bit unit), `nb` (counter 1: data bytes, reload written by the host = L) |
| Channels | 1: `D` = channel 0, msb |
| Pins | LINE = pin 0 (uio[0]), `low`: driven low from load on |

The 17th undelayed row (`REQ -> B0`) spills into timed slot 4 (manual 8.6).
The net does not depend on priority: every pair of rows that share an IN
place has guards that exclude each other.

## How the net works (`tessera.pn`)

- **Provider.** It walks the FIFO stream C, L, D0..D(L-1), CRC_hi, CRC_lo in
  4-bit units (counter `k`). The nibble bytes (C, L, CRC 11..8) are loaded
  and their top 4 bits shifted away (`SK`). A data byte and the CRC low byte
  are two units each. The provider keeps a one-bit buffer (`B0`/`B1`) full,
  and each bit the encoder takes gives back `REQ`. After the last frame bit
  is taken it marks `EOS` and from then on gives 0 bits (the padding).
- **Encoder.** It runs on a free-running tick (`CLK -> CLK TICK`, period T =
  50) that starts at the SYNC fall. Each state decides at one tick, one bit
  at a time:
  - `DA`, high 1T: 0 gives a fall, 1 keeps the line high, EOS gives END.
  - `DB`, low 1T: 0 gives a rise, 1 gives one more T low.
  - `DB2`, high 2T: 0 gives a fall and then low 1T. 1 goes to `DC`, which
    decides at once: 0 gives a fall and low 2T, 1 keeps the line high to 3T
    (`HD`).
  - `HD` falls at 3T, and then `DB` decides between low 1T and low 2T.

  END is `DA` with EOS: the high goes on to 4T, then `GAP` lasts 1700 clocks.
- Padding falls out of the design. A codeword cut off at the end gets one 0
  from the EOS source. `DA` has `not EOS`, so a frame that ends on a codeword
  boundary goes straight to END.

## Host (`handin.py`)

- `setup()` loads the net. The initial marking is `GAP`, so the line stays
  low at least 1700 clocks before the first SYNC.
- Each `send()`:
  1. waits until the net is in `GAP` or `IDLE`;
  2. writes `COUNTER[1]` = L;
  3. pushes C, L and the first data bytes back to back, 4 bytes in all,
     while the gap timer is still running;
  4. pushes the rest, reading STATUS before each push;
  5. waits for the TX FIFO to be empty.

  Host words per message: 1 + 2 + L + 2 = L + 5, exactly the limit. Only
  `D0_FIFO` and `COUNTER` are written. The runner reported "host rule: OK"
  on every run.
- `finish()` only waits for `GAP` (no writes).

## pncheck (check_text on feat-safe)

```
states 1385, dead markings 0, pin waits 85
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {GAP}
```

`CLK -> CLK TICK` has `not TICK` so that 1-safety can be proved. The tick is
always taken one clock after it is made, so the row's delay is `T-2` and the
period is exactly T.

## How I checked the waveform

- I wrote my own strict decoder from TASK.md (`.tmp/decode.py`). It checks
  the class windows, SYNC and the low after it, the in-frame classes, END,
  the gap of at least 1000, the frame-duration rule, at least 8 bits, L ≤ 14,
  the exact sender symbols (padding), and the CRC.
- I ran it on traces from `kit/run_handin.py --preset feat-safe --tail 100000
  --max 16000000` for:
  - one edge-case set: the TASK example, L = 0, L = 14 all 0x00 (the densest
    stream for the host), all 0xFF, C = 0 and C = 15;
  - 12 random sets of 8 to 15 messages.

  All 13 sets decoded exactly, with no error.
- Measured runs:
  - H1 and G1: 50
  - H2: 100 to 102 (102 on the 110 cell, where `DC` decides 2 clocks late)
  - G2: 98 to 100
  - H3: 150
  - END: 200
  - SYNC: 249 high, then 51 low
  - frame D - N: -1
  - gap: 1702
  - longest run: about 260k clocks
- The TASK example frame gives the edges
  ^0 v4.98 ^5.98 v6.98 ^7.98 v10.02 ... v47.98 us. That is the sheet's list,
  within 1 clock.

## Hard, missing or unclear in the manual; decisions

- **Section 13 / 11:** there is no checksum support, and nothing points to
  a way round it. That is why I claim host help (see above).
- **Section 8.3:** I first wrote `when k == 0, nb != 0`. Only one counter
  guard is allowed per row. It is in the table, but it is easy to miss. I
  split the decision into its own place `ND`.
- **Section 3.2:** an inhibitor on a delayed self-loop resets its age while
  the inhibiting place is marked. The manual implies this ("not enabled →
  age 0") but does not show it. I took it into account with `after T-2` and
  checked the period in the trace.
- **Sections 7.2 and 9.5:** the manual does not say how fast a host can feed
  a FIFO. A STATUS read plus a push is about 400 clocks a byte. At first the
  frame started as soon as C landed and then waited on a late CRC byte (a
  124-sample high). I fixed it on the host: push the first 4 bytes while the
  gap timer still runs.
- **Decisions I was unsure of:**
  - The CRC split (nibble then byte).
  - The gap: 1702 clocks, inside the 1500 to 3000 the sheet says a sender
    should use.
  - Small skews: SYNC 249/51, and 102/98 on the 110 cell. They are well
    inside the windows and the duration rule.
  - The capture start: the decoder starts at the load's low. The level is
    the same when setup() returns.
