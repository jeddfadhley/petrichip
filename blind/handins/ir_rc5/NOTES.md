# ir_rc5 on PetriChip (feat-safe): notes

## Claimed grade: **pass**

The net makes every bit and all the timing: S1, S2 (the inverse of command bit 6),
toggle, address and command, the Manchester halves, the idle gap before the first
frame and the gap between frames. The host pushes the three message fields unchanged,
one raw byte each. These are 3 host words per message (the limit is 6) and 0 in finish():
- `toggle` (0/1) -> D0_FIFO (channel CT, lsb)
- `address` (0-31) -> D1_FIFO (channel CA, msb)
- `command` (0-127) -> D2_FIFO (channel CC, msb)

The host does no bit work: no packing, no shifting, and S2 is not computed on the host.
The net skips the unused high bits itself: it shifts CA 3 times and CC once (`PS` rows)
before S1.

## Resources (`ir_rc5.pn`)
- Places: 17 of 32 (START GAP IDLE L1 L2 PS S1A S1B S2A S2B TA TB AA AB CA_ CB END)
- Rows: 25 of 40. 17 are delayed (timed slots 0-16) and 8 are immediate (slots 24-31).
- Counters: 4. g (gap, 102 half bits), p (3 pre-shifts), n (5 address bits),
  m (6 command bits).
- Channels: 3 (0 toggle, 1 address, 2 command)
- Pins: pin 8 (uo_out[0]) only. It is declared `high`, and setup() calls
  `bench.reset(start_high=True)`, so the line is high from clock 0 with no dip at load.

## Timing design
- H = 44444 clocks = 888.88 us per half bit. Every half is a delayed row
  `after H-1` into the next delayed row, so every half is exactly H clocks. The
  "data" pin action and the bit1/bit0 branch rows act at the half boundaries.
- Bit value v: the first half drives `data` (v), then the middle row branches on the
  end bit to drive !v and shifts. For S2 it is the other way round (the branch first,
  then `data` of c6).
- After each frame, and once after the load, the GAP loop waits 102 half bits
  (90.7 ms) before it takes the next message. The first S1 starts 91.65 ms after the
  line goes high (limit 84.44). The S1 middles are 115.55 ms apart (limit 108.09).
- send() waits, with free reads of D2_CFG, until the previous command byte has been
  taken. Then it pushes, so each FIFO holds at most one message. finish() waits until
  D2 is empty and the net is back in GAP/IDLE/END. It returns about 2,700 clocks after
  the last edge.
- The run with 8 messages takes 46.3 M clocks (the limit is 120 M).

## pncheck (check_text, feat-safe)
states 140, dead markings 0, pin waits 16. Every check PASSes: 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock freedom, and
home {GAP}.

## How I checked the waveform
I wrote `.tmp/check.py`, a decoder written only from TASK.md. It reads the
`run_handin.py --trace` output and, for pin 8:
- splits the edges into frames (a gap of more than 3 half bits starts a new frame)
- checks every interval inside a frame is H or 2H within 5 % (worst error seen: 0.001 %)
- decodes the 14 bits from the levels at mid-bit ±H/2, and compares them with
  S1=1, S2=!c6, T, a4..a0 and c5..c0 worked out from the message
- checks the frame ends high, the initial idle from first high to the S1 start, the
  S1-middle spacing, and that the last edge comes before finish() returns
  (compared by hand with the total clocks minus the 1000-clock tail)

Runs: a fixed set of 8 messages (all-zero, all-ones, the TASK example, command 64 and
command 63 for the S2 boundary, and others), and 4 random sets of 8 messages, on the
fast core. All decode correctly, and the host rule is OK. I also ran 2 messages on
`--core plain` (model.py itself) and got an identical result.
I could not run the RTL here.

## Manual: what was hard or unclear, and decisions
- Section 3.5 says what `data` drives, and section 3.1 that data guards read the end
  bit from before the edge. The manual does not say outright that a row may guard on
  `CH bit1` and `shift CH` in the same row, and still see the pre-shift bit. I relied
  on "all actions use values from before the edge", and the model confirms it.
- Section 5.3 / the bench docstring: it was not clear whether the load's PIN_OUT write
  would glitch pin 8. With start_high and `pin IR = 8 high`, the trace shows no
  change. Pins 9-14 do drop low at load, because they are not declared. TASK.md
  judges pin 8 only, so I left them.
- The section 13 limit on DELAY (65,536 clocks, 1.3 ms) is just enough for one half bit
  (44,444). The gaps between frames need a counter loop.
- Host rule: TASK.md allows fields "split into bytes or words as you like". To stay
  clearly inside it, I chose raw bytes, one per field, and let the net do the
  alignment shifts. It costs 3 words; packing would cost 2.
- Unsure: how the judge defines "the start of S1" for the initial idle. S1's first
  half is high, like idle, so I took it as one half bit before the first falling edge.
  The margin is about 7 ms either way.
- Unsure: the extended-RC-5 field mapping is taken from TASK.md as written: S2 is the
  inverse of command bit 6, and the command bits sent are 5..0.
- The runner's default `--max` is 50 M clocks, while TASK.md allows 120 M. My run
  (46.3 M) fits both.
