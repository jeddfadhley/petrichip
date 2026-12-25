# f12b — PLAID sender: notes

## Grade claimed: **pass with host help**

What the host computes: **the bit interleaving.** In `send()` the host writes C
into counter X's reload register (1 word). It then pushes the 12·C data bits
into D0 in the order the slots are sent: row 0 = bit 11 of channels 0..C-1,
row 1 = bit 10, …, row 11 = bit 0. They are packed MSB first,
ceil(12C/8) words. So the host does a transpose: it reorders bits and does
nothing else.

The net does everything else:
- all CLK/DAT timing: the 150-sample SYNC, 50/50 slots, DAT 25 after each
  fall, DAT up 25 before the SYNC rise, DAT back to 0 after the burst, the GAP;
- the framing: one burst per message, 13 rows of C+1 slots;
- every row parity;
- the whole column-parity row 12: a parity queue in channel D1, updated with
  `p xor d` on every data slot.

The host computes no parity, no timing and no line code. But TASK.md says the
framing must come from the net, and the slot order is arguably part of the
framing. That is why I do not claim a plain "pass".

**Why the transpose is not on the chip (I tried to design it first).** Row 0
needs bit 11 of every channel. So the whole message (up to 96 bits plus
parity) must be held on the chip, in an order the net can read with a
stride of 12. A shift register can only be read at its end bit, so this means
keeping each 16-bit channel word in two recirculating byte rings:
- ring A, ch0↔ch1 bridged, high bytes;
- ring B, ch2↔ch3 bridged, low bytes.

One bridged pair holds at most 10 bytes, so both rings are needed. Every slot
needs 8 data-action rows to rotate the rings. Add special cases for C=1 and for
draining after row 12, a 16-bit rotation through scratch pins, a pre-pass that
finds C and puts the column parity into the word, and the slot/row counters.
My most careful count was about 50 rows, against the 40 on `feat-safe`. Rows
are the limit, not places or speed. So the on-chip transpose does not fit as
far as I could design it.

## Resources (feat-safe)
- Places: 25 of 32
  - clock thread: TL TD TH TR SY
  - data thread: IDLE ST0 ST1 V DB1 DB0 XS XN NX PS RC RC2 NR V12 Z PS12 FE GAP
  - row parity: RP1 RP0
- Rows: 34 of 40. Delayed rows: 7 of 24.
  - TL→TD after 23, TH→TR after 24, TR→TL after 49, TR SY→TL after 149
  - XS→XN after 2, RC2→RC after 2, GAP→IDLE after 999
- Counters: 4 of 8.
  - X: data slots left in the row; reload = C, written by the host.
  - R: rows, reload 12.
  - B: bits left in the D0 byte, reload 8.
  - Q: shifts of the parity queue per row, reload 8.
- Channels: 2 of 4.
  - D0, msb: the slot stream from the host.
  - D1, msb, `in PQ`: the column-parity queue, one bit per channel. It is
    recirculated to 8 shifts per row, so channel 0's bit is back at the end
    at the start of each row.
- Pins: 0 CLK, 1 DAT, 2 PQ (a scratch pin feeding D1's shift input; not judged).

## pncheck (`check_text(text, PRESETS["feat-safe"])`)
`states 1351, dead markings 0, pin waits 28`. Every check passes:
- 1-safety
- pin-driver exclusion
- counter-action exclusion
- channel-action exclusion
- deadlock freedom
- home {IDLE RP1}

## How I checked the waveform
- I wrote `decode.py`, a strict decoder taken only from TASK.md. It checks:
  - the first and last sample are idle;
  - high and low runs are inside their windows;
  - the hold rule (±10 around every fall);
  - each burst starts with a SYNC, and every SYNC has value 1;
  - K = 13(C+1);
  - odd row parity and even column parity.

  It also warns about any departure from the nominal sender timing: high
  50/150, low 50, every DAT edge exactly at fall+25 or 25 before the first
  SYNC rise.
- `.tmp/drive.py` runs the hand-in on the bench the same way the runner does.
  It records from `bench.cycles` at the moment `setup()` returns, through to
  100,000 clocks after `finish()`, then decodes. 9 random tests of 8-16
  messages, C = 1..8, values 0..4095, plus [2748,5], [4095]*8, [0] and
  [0]*8: every message decoded exactly, with 0 errors and 0 timing warnings.
  The longest run was about 0.3 M clocks.
- `kit/run_handin.py … --preset feat-safe --tail 100000 --max 16000000
  --trace` reports `host rule: OK`. Each send uses 1 + ceil(12C/8) words against a
  limit of ceil(12C/8) + 4: for example 4/7, 13/16, 3/6 and 12/15. finish
  uses 0.
- From that trace, the frame for [2748, 5] matches TASK.md's example
  exactly:
  - CLK edges at 0, 150, 200, 250, … from the SYNC rise;
  - DAT edges at -25, 275, 675, 875, 1275, 1475, …

## Manual: hard, missing or unclear
- §7.3 / §7.2: there is no way to recirculate a byte through a channel's own
  TX FIFO. The bridge only goes to the fixed partner. There is also no
  "TX FIFO not empty" or "FIFO full" guard. A `push` into a full partner
  FIFO silently drops the byte. This is what makes on-chip buffer rings
  expensive in rows.
- §3.5: one data action and one channel per row. Moving or rotating
  multi-byte data therefore costs one row per action. That is the binding
  limit here.
- §4 rule 7 and §3.5 `shift`: the latency from a pin driven by the net to a
  `shift` sampling it is spread over two rules. I took drive at edge k, shift
  at k+3, and wrote `after 2` after the drive row. The model confirms it.
- §5.3 / the bench docstring: before `load()`, pins 0-7 float. On the bench
  they are pulled up, so CLK and DAT read 1 until the load writes `PIN_OE`.
  This is harmless, because the capture starts after `setup()`, but it is
  easy to miss.

## Decisions I was unsure about
- **Calling the interleave "host help".** I decided the slot order is framing,
  so I claim "pass with host help", not "pass".
- **Telling the net C.** The host writes C into a counter reload register; I
  count C as one of the message's values (its length). It is written only
  while the net is IDLE, which the host learns from free MARK reads.
- **One message per burst.** Each burst is SYNC + one frame. After the burst
  the net holds CLK low for at least 1000 samples (a GAP of 20 µs) before it
  accepts the next message.
- **Keeping the FIFO fed.** The host pushes into D0 while the frame runs,
  waiting with free STATUS reads whenever the FIFO is full. The net needs a
  new byte only once every 8 data slots (≥ 800 clocks) and a push takes
  about 200, so it stays ahead. If the host were ever late, the timing would
  stretch: the net waits for the byte.
- **Ending the run.** `finish()` waits, with reads only, until the net is
  IDLE, so the last frame is complete before the 100,000-clock tail.
