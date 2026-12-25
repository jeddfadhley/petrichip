# f17a SEESAW sender: notes

## Claimed grade: **pass**

The host passes only the message's values: per message it writes the byte
count n into counter 0's reload register (1 word) and the n data bytes into
D0_FIFO (n words): n + 1 words, limit n + 4. `finish()` writes nothing. All
other host activity in send()/finish() is reads (MARK to wait for the net's
IDLE place, STATUS to wait for FIFO room). The header, the cell coding and
timing, the CHECK byte (rotl8/XOR chain, seed 0xA5) and the gap all come from
the net. setup() only loads the net; it pushes no bytes, so not even the
0xA5 seed comes from the host.

## Resources (feat-safe)

| | used | limit |
|---|---|---|
| places | 32 | 32 |
| rows | 39 | 40 |
| delayed rows | 19 | 24 |
| counters | 2 (0 = bytes left, host-written reload; 1 = cells per byte) | 8 |
| channels | 3 (0 = data, 2 = 0xA5 constant with bridge, 3 = CHECK register) | 4 |
| pins | 0 = LINE; 1 = X, 2 = Y1, 3 = Y0 (scratch, read back through their own pads; not judged) | |

How it works:
- **CHECK in the net.** Channel C (3, msb, `in X`) is the check register. Per
  data byte: one shift with X = C's bit 7 (rotl8), then for each data bit, msb
  first, X := d (`X data D`), toggled if C's bit 7 is 1 (`G -> T when C bit1
  do X toggle`), then `shift C` 3 edges later (pin readback delay). After 8
  such shifts C = rotl8(C) XOR d. After the last data byte the cells of C
  are sent the same way as data cells.
- **Seed 0xA5.** Nine one-shot init rows shift 1,0,1,0,0,1,0,1 from pin X into
  channel A (2). A is bridged: `push A` at the end of every gap copies 0xA5
  into C's TX FIFO, and the header row `load C` takes it.
- **Cells.** Each cell's two bits are put on pins Y1, Y0 (`data D` or `data C`)
  and read back with pin guards to pick the LOW timer (1, 3 or 4 u) and the
  HIGH timer (1, 3 or 4 u). u = 100 clocks = 2 us.
- **Framing.** Header HIGH 200 clocks; gap 2500 clocks from the GAP row plus
  host time (measured 3300+ clocks); count of data bytes from counter 0.

## pncheck (check_text on feat-safe)

states 1142, dead markings 0, pin waits 281. PASS on 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock
freedom, and home `{IDLE FIRST}` reachable from every state.

## How I checked the waveform

`.tmp/check.py` (my own strict decoder written from TASK.md's receiver
procedure: sample-0 level, header 40..999, gap >= 1000, LOW >= 40, HIGH
40..999, cut-off, the integer class inequalities with "exactly one class",
cell count, CHECK) runs `kit/run_handin.py` with a wrapper hand-in that
records `bench.cycles` when setup() returns, and decodes the trace from that
sample with a 100,000-clock tail. Results: seed 0 (the examples [18,200],
[27] plus 6 random), seeds 1, 2, 3 with 16 random messages each (lengths 1,
16 and random, bytes 0, 255 and random): every message decoded, in order, no
error; host rule OK. Measured runs: value 0 L 298-305 H 100; value 1 L
398-405 H 300; value 2 L 298-305 H 400; value 3 L 98-105 H 300 (all well
inside the windows). The longest run (16 x up to 16 bytes) took about 576k
clocks, far below 16M. The `--core plain` trace (model.py) equals the C-core
trace bit for bit.

## Hard, missing or unclear; decisions

- Section 13 says "no checksums"; the check is done by building XOR from
  `data` + `toggle` on a scratch pin and reading it back into a channel's
  shift (sections 3.5, 4 rule 7, 5.1). The manual does not show this
  pattern; I relied on rule 7 (readback after 3 edges) and used `after 2`
  so shift happens 3 edges after the last change of X.
- Section 7.3 (bridge) does not say whether the bridged channel's register
  is kept after `push` (I assumed "copies", as for push in 3.5; confirmed on
  the model: every message's CHECK is right).
- LOW runs vary by up to 7 clocks (the first cell of a byte has a longer
  path: byte rotate and load). I did not equalise this; it is < 7 % of the
  shortest LOW and the windows are x/÷ 1.25.
- I took "u per cell" freely and used one u = 2 us everywhere.
- The host waits (reads only) until the net is IDLE before writing the next
  message's count, so the reload of counter 0 can never hit a message in
  flight. This only lengthens the gap.
- Places are all used (32/32); there is 1 spare row.
