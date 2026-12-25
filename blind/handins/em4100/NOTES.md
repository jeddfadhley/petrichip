# EM4100 tag transmitter on PetriChip (feat-safe)

## Claimed grade: **pass**

The net does all the protocol work: the header, Manchester coding and bit timing,
the ten row parities, the four column parities and the stop bit. The host
pushes only the message's five bytes and says "no more messages" once.

- `send()`: 5 host words (limit 9): customer, id[31:24], id[23:16], id[15:8],
  id[7:0] into D0, using `bench.send`, which waits (free STATUS reads) while
  the 4-byte FIFO is full.
- `finish()`: 1 host word (limit 4): counter `e`'s reload register = 1 (an
  allowed register). The net reads it with `reload e` when it has been idle
  with no byte waiting. finish() then polls MARK and PIN_OUT (free reads) until
  the net is in `DONE` and pin 8 is low.

## Resources (feat-safe: 32 places, 40 rows, 24 timed, 8 counters, 4 channels)

| Item | Used |
|---|---|
| Places | 27 |
| Rows | 39 of 40 (all slots but 23) |
| Delayed rows | 5 (mid-bit toggle, second half, frame start, idle check, final fall) |
| Counters | 3: `h` header ones (reload 8), `n` bytes to load (reload 4), `e` end flag (reload 0, host sets 1) |
| Channels | 1: D0, `msb`, TX FIFO only |
| Pins | pin 8 (uo_out[0]) only. No other pin ever changes (checked in the trace) |

The 34 undelayed rows spill past the 16 immediate slots into timed slots
(section 8.6). The net does not depend on priority: rows that share an IN
place have guards that exclude each other.

## How it works (em4100.pn)

- **Bit engine**, 4 rows: `C V1 -> A NX do DQ high` / `C V0 -> A NX do DQ low`
  at the start of a cell, `A -> B after H-1 do DQ toggle` at mid-cell,
  `B -> C after H-2`. The period is exactly 2H = 25,600 clocks whatever the
  data, so the grid cannot drift. Each emit row puts a token in `NX`, which
  asks the sequencer for the value of the *next* cell. The sequencer answers
  within a few clocks.
- **Sequencer**: `NX`-consuming rows put a token in V1 or V0, depending on the phase:
  header (counter `h`), data bits (`D0 bit1`/`bit0`, then `shift D0`), row
  parity (place `R`), column parity (places `C1..C4`), stop.
- **Parity in places**: a 1 data bit toggles `R` (merged into the data rows)
  and `C<col>` (merged into the column-ring rows `COL1..COL4`). The row parity
  row consumes `R` and the column-parity rows consume `C<i>`, so all five are
  empty again for the next frame.
- **Stop bit**: after the four column-parity bits the ring goes back to the
  row-parity rows. `R` is always empty there, so they emit the 0 stop bit.
- **Frames**: `IDLE NX -> V1 HDR H1 after 2H-1 do load D0, reload h`. The first
  frame starts one bit time after its first byte arrives. The line has been high
  since the load. Back-to-back frames start 1 clock after the previous stop
  cell. A late host makes a high gap, which is allowed.
- **End**: `IDLE -> CHK when D0 empty after 4H-1 do reload e`, then
  `CHK -> IDLE when e == 0` or `CHK -> DONE when e != 0 after 2H-1 do DQ low`.
  The line falls 25,602 clocks after the last stop-bit cell ends and then
  stays low.

## pncheck (check_text on feat-safe)

```
states 24954, dead markings 0, pin waits 1088
PASS 1-safety, pin-driver exclusion, counter-action exclusion,
     channel-action exclusion, deadlock freedom (terminal {C NX DONE}),
     home-state reachability (home = initial marking {C NX IDLE})
```

## How I checked the waveform

I wrote `check_trace.py` (in this folder) from TASK.md alone. It builds each
message's 64 expected bits (header, nibbles MSB first with even row parity,
column parities, stop 0), then walks the pin-8 transitions of a
`run_handin.py --trace` file:
- one rise, then at least 25,600 − 200 clocks high before the first cell
- in each frame a transition at every mid-cell, and at a cell boundary only
  where two equal bits meet, each within ±200 clocks of the grid measured from
  the frame's first transition; Manchester decoding must give the expected
  bits
- no overlap between frames, the line high in gaps, exactly one final fall,
  and nothing after it

Runs, all `CHECK PASS` and `host rule: OK`:
- 5 messages (0x7F/0x12345678, all zeros, all ones, two mixed): fast core
- 10 random messages, including customer 0 with id all ones, and 255 with id 0:
  fast core
- 1 message on `--core plain` (model.py itself)
- 6 messages with a slow host (`.tmp/slow_handin.py`): 100k clocks late at the
  start, and 3M, 1.7M and 78k clocks late between messages. These give idle-high
  gaps and the IDLE/CHK loop, then a clean restart.

Every transition inside a frame is exactly on the grid (worst error 0 clocks).
The idle time before the first frame is 26,341 clocks. The gap between
back-to-back frames is 1 clock.

## What was hard, missing or unclear in the manual

- **No XOR or parity (section 13: "no checksums").** The parities had to be
  built from places. A toggle needs two rows (consume if marked, produce if
  `not`), so the four column parities cost 12 ring rows and 8 emit rows. The net
  fits in 39 of 40 rows only because the stop bit reuses the row-parity rows,
  the `R` toggle is merged into the data rows, and the frame start absorbs the
  stray `NX`.
- **Section 8.3 / 2:** a row has only one channel. So "D0 is empty and D1 has an
  end-marker byte" cannot be one row. That is why I signal the end through a
  counter reload register, which the host rule allows in finish().
- **Section 9.3:** `home` passed although `DONE` is dead. I take it that states
  declared `terminal` are left out of the home check. The manual does not say so.
- **Section 5.3 / bench:** it was not clear at first whether the first rise
  must come from a net row. I decided that a `pin DQ = 8 high` declaration counts
  ("goes high when the net is loaded"), since load() writes PIN_OUT at its end.

## Decisions I was unsure about

- **Final fall: about one bit after the last stop-bit cell, not at the cell
  boundary.** At the boundary it could look like the first half of a 0 bit.
  After a high gap it is the same as an idle gap followed by the tag leaving
  the field.
- **Gap of 1 clock between back-to-back frames.** TASK.md allows zero or longer.
  The judge measures each frame's grid from that frame's first transition.
- **Telling the end from a late host.** The net never ends on a timeout alone:
  it falls only when the host has written the end flag in finish() and D0 has
  been empty for two bit times.
- **Bit order on the wire:** V = customer·2^32 + id, sent as ten nibbles, most
  significant first, each MSB first. This follows TASK.md literally.
