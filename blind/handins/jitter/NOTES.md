# jitter on PetriChip (feat-safe): NOTES

## Grade claimed

**partial**: messages with P = 500, 5000, 50000 and 500000 are sent and come out
exact. Messages with **P = 10 or P = 50 do not fit**, and the host skips them,
so they produce no burst at all. The reason is **rows**, made worse by host
speed (details below).

Which messages work: every message with P in {500, 5000, 50000, 500000}, 1 to 8
delays, any d from 1 to P/2-1. A message with P = 10 or 50 gives no edges. The
messages after it are not affected.

## How it works

The net makes every edge, and every time comes from the net. The host only
passes the fields, split into bytes:

| Field | Where the host puts it |
|---|---|
| P | its low byte, pushed into channel 2 (`HD`). This also starts the burst. |
| len(delays) | reload register of counter `cn` (4) |
| d, bits 7-0 | reload register of `c0a` (2) or `c0b` (3), alternating from one cycle to the next |
| d, bits 15-8 | reload register of `c1` (1) |
| d, bits 23-16 | reload register of `c2` (0) |

The host writes a reload register only when its value changes. It writes it
only after the net has taken the previous value, and before the net needs the
new one. To know when, it reads `COUNTER 4` (the cycle counter) and `MARK`.
Reads are free. Most host words per message: 1 + 1 + 3n = 26 for n = 8
(limit 27). The runner's log showed no message over its limit.

Net (`jitter.pn`):
- **Header decode**: load the P byte (msb first) and branch on 2 bits. The four
  low bytes 0xF4, 0x88, 0x50 and 0x20 differ in bits 7 and 6. The branch picks
  a mode place `MA`..`MD`, which stays marked for the burst.
- **Master tick**: one self-loop per mode with period H = P/2. For P = 500000
  it is a 4 x 62,500 loop on counter `cq`. Each tick goes through a parity
  pair EV/OD. Every tick toggles CLK through `KW -> - after 3`, which is 5
  clocks after the tick. Each even tick also decrements `cn` and starts the
  delay machine, or ends the burst when `cn == 0`.
- **Delay machine**: `DS -> S2` (reload c2), a 65,536-clock loop on c2, a
  256-clock loop on c1, then a 1-clock loop on c0a or c0b, chosen by the parity
  places PA/PB. SIG goes high exactly 4 + d clocks after DS. The CLK rise is
  also 4 clocks after DS, so SIG rises at CLK rise + d.
- **SIG fall**: one timer per mode, `after H-1`, reading the mode place. It
  starts at the SIG rise, so SIG falls at rise + d + H = CLK fall + d. For
  P = 500000 it is a 4 x 62,500 loop on counter `cr`.
- **End**: the even tick with `cn == 0` marks END. `END Mx -> IDLE when not SH`
  waits for the last SIG fall. finish() waits for IDLE.

## Resources

- Places: 21 of 32
- Rows: 35 of 40. 13 are delayed (of 24 timed slots). 22 are undelayed; 6 of
  them spill into timed slots (manual 8.6). No row depends on priority: every
  pair of rows that share an IN place has guards that exclude each other.
- Counters: 7 of 8 (c2, c1, c0a, c0b, cn, cq, cr)
- Channels: 1 (channel 2, header only)
- Pins: CLK = 8, SIG = 9, push-pull, start low

## pncheck (check_text on feat-safe)

```
states 80, dead markings 0, pin waits 32
FAIL  1-safety (no OVERFLOW): token arrives at marked place(s) {TK}
      path: IDLE->H7, H7->H6A, H6A->MA TK EV, MA->MA TK
PASS  pin-driver exclusion (no PINCLASH)
PASS  counter-action exclusion
PASS  channel-action exclusion
PASS  deadlock freedom
PASS  home-state reachability: home {IDLE PA}
```

The 1-safety FAIL is a false alarm caused by timing, which pncheck ignores.
In the path, the master loop ticks again before TK has been consumed. TK is
consumed on the clock after it is made, and the next tick comes at least 250
clocks later. I could not add a `not TK` guard to the master rows: they are
delayed rows, and any break in their enabling resets the age (manual 3.2).
On every model run STATUS showed no OVERFLOW and no PINCLASH.

## How I checked the waveform

- `.tmp/check.py` is a checker I wrote from TASK.md. It reads the `--trace`
  file and finds every CLK (bit 8) and SIG (bit 9) edge. For each delay it
  checks:
  - CLK high = P/2;
  - rise-to-rise = P within a burst;
  - SIG rise = CLK rise + d and SIG fall = CLK fall + d;
  - SIG falls before the next CLK rise;
  - the gap to the next burst is at least P;
  - the edge counts are 2 x (number of delays);
  - both lines are low at the start and at the end;
  - no other output pin moves.
- `.tmp/m1.json` holds hand-written edge cases: d = 1, d = P/2-1, 255, 256 and
  65536; P = 500 with 8 delays; back-to-back d = H-1 cycles. It was run through
  `kit/run_handin.py` and checked: OK. It was also run with `--core plain`
  (model.py itself), and that trace is byte-identical to the fast core's.
- `.tmp/gen.py` generates random message sets. I checked 8 seeds of 12
  supported messages each (up to 9.7 M clocks), and 3 seeds that mix in
  P = 10/50 messages, checking only the supported ones. All OK. Host rule OK
  every time, and the host was never late (an internal counter stayed 0).
- I also checked the checker itself: if it is told to expect the skipped
  P = 10/50 messages too, it reports errors.

## Why P = 10 and P = 50 do not fit

- A counter can only be loaded from its reload register, and only the host
  writes that register. A register access takes about 204 clocks. So per-cycle
  delays can come through counters only if a cycle is long enough for the host
  to keep up. With two C0 buffers this holds for P >= 500; P = 50 has 50-clock
  cycles and P = 10 has 10-clock cycles.
- For those P, d would have to come through a TX FIFO as bits. A binary
  wait engine needs 2 rows per bit: 10 rows for d <= 24, plus a relay row
  pair, because 8 delays do not fit in one 4-byte FIFO at P = 50. Each extra
  mode also needs a decode node, a master row, a SIG timer and a cleanup row.
  That is about 56 rows in all, against 40.
- For P = 10 there is a second limit. H = 5, so any engine with more than
  about 4 clocks of overhead before the CLK edge cannot keep the period.

I also could not make H = P/2 from P inside the net with counters. A counter
moves by one per clock, so it cannot halve a count, and channel bits cannot
be loaded into a counter. So H has to come from per-mode rows, and the P byte
is decoded.

## Hard, missing or unclear in the manual

- **6 / 7 (counters, channels)**: there is no way to move a data byte into a
  counter, and no way to compare counters. These two gaps shaped the whole
  design; the manual says so only indirectly (13, "No arithmetic").
- **3.2**: the age reset on any disable is clear and important. It rules out
  adding inhibitor guards to delayed rows to make pncheck happy.
- **9.5 COUNTER**: "read: current value, write: reload register". This is
  clear, and I relied on it for the host's progress reads.
- **5.3 / Host**: I could not tell whether the host may wait (by reading) for
  the net's progress before writing the next reload values. I decided yes: the
  host only passes field bytes, never computes timing, and the net makes
  every edge.
- **Decided, unsure**: (1) Pushing only the low byte of P. It is one of P's
  bytes "as given" and identifies P among the allowed values. (2) Skipping
  unsupported messages instead of sending a wrong burst. (3) Writing only the
  reload registers whose value changed. (4) The host keeps a running cycle
  parity to choose c0a or c0b. This is bookkeeping, not protocol work.
- **8.6**: with 22 undelayed rows, 6 rows spill into timed slots (slots
  13-18). The manual warns about this. My net does not depend on priority.
