# PWB transmitter: notes

**Grade claimed: pass.** The host computes nothing: it pushes the message's
bytes, unchanged and in order, one host word per byte (limit: bytes + 4), and
otherwise only reads. `finish()` writes nothing.

## Resources (feat-safe)
6 places, 9 rows, 6 of them delayed, 1 counter (bits left), 1 channel (D0, msb).

## How it works
- `IDLE -> START` loads the first byte and raises DATA. Start and bit pulses
  and lows are each one delayed row; the net branches on the channel's end bit.
- After 8 bits the net loads the next byte, or, if the TX FIFO is empty, ends
  the frame and holds DATA low for 160 us (`GAP`) before `IDLE`.
- So the end of a frame is "no more bytes", not a length sent by the host. This
  puts two duties on the host:
  - Keep the FIFO fed inside a frame: one byte lasts at least 8000 clocks, a
    STATUS read plus a push about 400-500.
  - Queue nothing of the next message before the frame is over: `send()` first
    waits for `IDLE` by reading MARK (reads are free).

## pncheck
28 states, no dead markings, every line PASS (1-safety, pin exclusion, counter
exclusion, mutex of all places, deadlock freedom, home `IDLE`).

## Waveform check
`check.py` (run from the repository root) runs the hand-in through
`kit/run_handin.py` with traces and decodes them against TASK.md's limits, then
compares the frames with the messages: 1- and 16-byte messages, every length
1..16, all-zero, all-one and random bytes, 26 message sets on the fast core and
the first 4 again on the plain model. Measured, in clocks of 20 ns:

| Item | Measured | Limits |
|---|---|---|
| start | 2000 | 1750-2250 |
| bit 0 / bit 1 | 500 / 1000 | 400-600 / 900-1100 |
| low in a frame | 500, or 501 between bytes | 400-600 |
| low between frames | at least 8539 | at least 7500 |

No RTL here, so the RTL rerun is not checked by me. The extra low clock between
bytes is the immediate `LOW -> LOW` load hop; it is 20 ns and was left in.

A bug the check found and I fixed: `send()` first also accepted `GAP` as "frame
over". A message queued during GAP then let the following one join its frame.

## The manual: hard, missing or unclear
- Nothing blocked the work. Sections 3.2, 3.5, 7.2, 10.1 and 10.2 were enough.
- Section 7.2 suggests `CH empty` for "no more bytes, so finish", but does not
  warn that back-to-back messages then merge unless the host waits. A pattern
  for message boundaries (section 11) would help.
- Section 3.2 does not say outright that a delayed row's wait starts anew when
  its guard changes through its own net's action (here `n` after the reload);
  it follows from "if any condition drops". The model confirms it: 501 clocks.

## Decided unsure
- TASK.md's public spec, spec/SPEC.md, is not in this directory. I used only the
  facts in TASK.md.
- Gap of 160 us, not 150, for margin. The real gap is a little longer, because
  the host starts pushing only after it has seen `IDLE`.
