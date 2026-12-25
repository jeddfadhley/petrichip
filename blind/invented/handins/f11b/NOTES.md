# f11b SKEW-PAIR sender: notes

## Claimed grade: **pass**

The host only pushes the message's values into D0's TX FIFO: N (one byte)
and then the N integers, so N+1 host words per message (the limit is N+4).
It writes no counters. `finish()` writes nothing. Everything else comes from
the net: the announce, the unit timing, the lead wire, the lag length, the
cell values, the CRC-8, the CRC byte, the zero padding, the even cell count
and the gap between messages.

What the host does besides that, all in reads, which are free:
- before each `send()` and in `finish()` it polls `D0_CFG` (TX empty) and
  then `MARK` (place IDLE), and waits until the previous message is over.
  It has to wait: the net pushes the CRC into D0's TX FIFO after the last data
  byte, so the next message's bytes must not already be queued there.
- `setup()` pushes the constant 0x18 into D2's FIFO once. This is the net's
  tap pattern (below). It is configuration and does not depend on any message.

## Design (skewpair.pn)

- U = 125 clocks (2.5 us), so S = 1500. All waits are exact: on the model every
  lead is exactly 6U after the one before and every lag exactly L·U after its
  lead. My decoder measured zero error on every duration.
- **Wire thread.** Announce: A falls, then every 4U B falls, A rises, B rises.
  A free-running cell clock (`CLK -> CLK TICK when not TICK after 6U-2`, period
  exactly 6U) starts at B's rising edge. Each TICK fires the lead row (B
  toggles if X is set, otherwise A). The lag comes U+2U·l1 later (P2 rows),
  then +U or +1 clock (P4 rows, which also toggle the other wire). These delays
  are trimmed so the lag is exactly L·U after the lead.
- **Fetch thread.** Starts at each lag (and, for cell 0, at B's rising edge in
  the announce). It shifts 3 bits out of D0 (msb first) into places X, Y1, Y0
  (marked = 1) and passes each bit to the CRC engine. For cell 0 it first
  shifts out N's 4 top bits (always 0) without sending them: target TS,
  counter s. This leaves 2U (≥ 250 clocks) for each cell's fetch, which takes
  about 170.
- **Bytes.** When k (bits left in D0) reaches 0, the next byte is loaded if one
  is waiting. If the FIFO is empty, the data are over: `push C` sends the CRC
  register to D0's TX FIFO (channel 1 is bridged), and it is loaded and sent
  like a data byte. After it, D0 fills from pin Z (held low), so the padding
  is zeros. Mode places: MD, then MC, then PAD.
- **End of a message.** At the first bit of a cell, if PAD is set and A is high
  (so an even number of cells has been sent), row
  `GO2 T0 PAD FA -> GO END` fires. That cell is not sent, and at the next TICK
  `TICK END CLK -> IDLE CR` stops the clock and starts the C reset. At that
  check, PAD can only have been set before this cell or on its own first bit,
  so the cell is all padding. A new announce waits `after GAP-1` (1000) once
  the next N byte arrives. This gives ≥ 1250 idle clocks after the last edge.
- **CRC-8 (0x31, init 0xFF) in channel C.** C's register holds c, aligned
  (c7 is the end bit). For each stream bit (including N's 4 hidden zero bits)
  the engine takes 9 steps:
  1. F (C's fill pin) and H are set to fb = c7 xor b, then C is shifted.
  2. 8 rotation steps follow: F = end bit, toggled when the pattern bit is 1
     and H is high, then shift.

  The rotation leaves C aligned again with c4 and c5 XORed with fb, which is
  `(c<<1)^0x31` when fb is 1. The tap positions come from a second register, M
  (channel 2, pin G is its 9th bit). It is a 9-bit ring that advances once per
  step, so its phase repeats every bit, and it holds 0x18 + G=0 (taps on steps
  4 and 5). Counter q counts the 9 steps. Between messages, the loop CR shifts
  eight 1s into C (C = 0xFF again).
- Priority is used twice, and both rows are pinned to slots with `@`. The
  byte-load row is in slot 0, above the CRC push, so a waiting byte goes first.
  The END row is in slot 1, above `GO2 T0 -> GO T1`.

## Resources (feat-safe)

| | used | of |
|---|---|---|
| places | 31 | 32 |
| rows | 40 | 40 |
| delayed rows | 12 | 24 |
| counters | 4 (k, q, r, s) | 8 |
| channels | 3 (D0 data, C CRC + bridge, M pattern) | 4 |
| pins | A=0, B=1 (judged); F=2, H=3, G=4, Z=5 (internal, driven) | |

All 40 rows are used, so nothing more could be added to this net.

## pncheck (`check_text(text, PRESETS["feat-safe"])`)

```
states 62948, dead markings 0, pin waits 11132
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {IDLE RDY GO}
```
The `home` line is needed because `INIT` is a one-shot start-up place. An
earlier version failed 1-safety on X, but only on a path that needs a 1 bit
in the zero padding. Giving the three bit-1 fetch rows a `not PAD` arc fixed
it. That arc changes nothing on the chip, because padding bits are always 0.

## How I checked the waveform

- I wrote my own strict decoder from TASK.md (`.tmp/decode.py`, not handed in).
  It checks idle at sample 0, the announce order, S range and 4-unit
  intervals, the 6-unit lead spacing, the lag wire and units, K, the zero
  padding, the CRC, gaps ≥ 1000 and that every edge belongs to a message. It
  also prints the worst |48d - 4kS|/S. It reproduces the worked example:
  {"data":[167]} gives cells 0 6 4 7 0 7 4 0.
- It decodes the pin trace of `kit/run_handin.py`'s flow, starting at
  `bench.cycles` when `setup()` returns (`.tmp/run.py` wraps setup to note it).
- Test sets, all passing with error 0 on every duration:
  - every N from 0 to 15 with all-0xFF data, and again with all-0x00 data;
  - 16 messages of 15 random bytes each: 747k clocks, limit 16M;
  - the example mixed with [] and short messages;
  - 18 random sets of 8 to 16 messages.
- `kit/run_handin.py ... --core plain` (model.py itself) gives the same clock
  count as the C core, and it reports "host rule: OK".

## Hard, missing or unclear in the manual

- §13 says "no checksums". A CRC therefore needs a construction of its own.
  The manual has no pattern for XOR, and nothing about using a shift register
  as a rotating memory through its own fill pin (the readback latency rules
  in §4 rule 6/7 are what make it work). A worked "XOR / rotate" pattern in
  §11 would help.
- §7.2 says `CH empty` cannot tell the end of a message from a late host. I
  use "FIFO empty at a byte boundary" as "data over". Two things make this
  safe: the host pushes all of a message's bytes in `send()`, and the net
  takes a byte only every ~2000 clocks, while a host write takes ~200.
  Decided, and noted here as a risk only for a much slower host.
- §5.3 / §9.5: polling MARK to learn the net's state is a free read, but
  it is easy to race: the place can change between two reads. The manual does
  not warn about this. I lost time to exactly that race; the fix was reading
  the FIFO first.
- §8.6: with more than 16 undelayed rows, the extra ones spill into timed
  slots and outrank the others. I needed 28 undelayed rows, so I pinned the
  two priority-dependent rows with `@0`/`@1`. The manual explains this well.
- §3.1: one channel per row means "test channel X, act on channel Y" is
  impossible. That cost rows in the CRC engine (separate C and M rows).
- Unsure: whether pushing the constant tap pattern in `setup()` counts as
  host help. I decided it does not: it is part of loading the net, like row
  words, and is the same for every message.
- Unsure: U = 125 is inside the allowed 50..150. Every sent duration is
  exact, so the ±3 % and ±2-sample margins are never used.
