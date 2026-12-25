# timing (LIRC raw pulse/space transmitter): notes

## Grade claimed

**pass.** The host does no computing. It splits each 16-bit value into its
two bytes (TASK.md allows "split into bytes or words as you like") and writes
them into the reload registers of counters 0 and 1. It also has to keep up
with the net (flow control, see below). Every edge is placed by the net.

## Design

The whole test is one alternating train: p0 s0 ... pN gap p0 ... . Each value
v (us) lasts exactly 50*v clocks, timed from one `reload cl` edge to the
next. The pin edge comes a fixed 4 clocks after that reload, so the spacing
between edges is exact.

Per value (r = the edge of `reload cl`):

- r: reload cl (the low byte). r+1: reload ch (the high byte).
- r+2 and r+3: if both are 0, go to STOP (the end marker, see below). Both
  paths that carry on are 2 hops long.
- r+4: drive IR high or low, chosen by a parity token HI/LO. Also `inc prog`.
- r+5 and r+6: v := v-1 as a 16-bit number. If cl != 0, `dec cl` and a
  plain hop. If cl == 0, `dec cl` (it wraps to 255), then `dec ch`. v >= 50,
  so ch >= 1 whenever cl == 0.
- PH loop: 12800 clocks for each unit left in ch, then 1 clock to exit.
  PL loop: 50 clocks for each unit left in cl, then 1 clock to exit.
- `START -> S1 after 41`: the fixed part comes to 9 + 41 = 50 clocks.
- Total: 12800*ch' + 50*cl' + 50 = 50*(v-1) + 50 = 50*v.

Host:

- setup(): loads the net. Pins 8-14 start low (no `start_high`).
- First value: write its two bytes to COUNTER0/1 (one 2-word burst), then
  push one byte into D0 to start the net (`IDLE -> S1 do load GO`).
- Every later value k: read COUNTER2 (`prog`, free) until it shows that
  value k-1 has started, so the reload registers are free. Then write value
  k's two bytes. The deadline is the end of value k-1, at least 2500 clocks
  later. The host needs at most about 760 clocks (one read, then a 2-word
  burst).
- finish(): once the last gap has started, write value 0 (2 words). After
  the gap the net reloads 0/0, goes to STOP and never moves the pin again.
  The line stays low. finish() then waits until MARK shows STOP.
- Host words: 2 per value, so 2*(len(durations)+1) per message. That is the
  limit minus 4, and minus 3 for the first message (it also carries the
  start byte). finish() uses 2 of its 4.

## Resources (feat-safe)

- Places: 15 of 32.
- Rows: 19 of 40.
- Delayed rows: 3 of 24 (`after 41`, `after 12799`, `after 49`).
- Counters: 3 of 8 (cl = 0, ch = 1, prog = 2).
- Channels: 1 of 4 (D0, used only for the one start byte).
- Pins: IR = pin 8 = uo_out[0], push-pull, `low` from load.

## pncheck (check_text, PRESETS["feat-safe"])

- **On the net as handed in** (reloads 0): 5 states. 1-safety,
  pin-driver exclusion, counter-action exclusion, channel-action exclusion
  and deadlock freedom all PASS. STOP is declared `terminal`.
- **Home state FAILs, by design.** The net is a one-shot. It starts once from
  IDLE, which the host triggers with a byte, and it never goes back there.
- **Variants.** With reloads 0, pncheck only sees the stop path. So I also
  checked copies with reloads (cl, ch) = (3, 2), (0, 2) and (5, 0), which
  reach the timer loops and the borrow path. Up to 67,841 states: every
  safety check and deadlock freedom PASS, and home FAILs as above.

## How I checked the waveform

I wrote `.tmp/check.py`, a decoder taken from TASK.md. It reads the
`--trace` file and finds every change on pin 8. It checks that the line
starts and ends low, that each interval has the right polarity, and that
each interval lasts exactly 50*value clocks: every duration, and every gap
except the last. It also checks that the number of edges is right, so there
are no extra edges.

I ran it with kit/run_handin.py, preset feat-safe:

- **Fast core:** 8 random test sets. Each fills up to 300 ms, with values
  across 50..65535, including 255, 256, 257, 512, 65280 and 65535.
- **Minimum values:** 30 messages of 81 x 50 us plus a 50 us gap, which is
  the worst case for host latency. 2,471 intervals.
- **TASK example:** the NEC repeat code.
- **Plain core:** a small set on `--core plain`.

All were exact to 0 clocks and the host rule printed OK. The longest run was
14.8 M clocks, under the 35 M limit.

## Hard, missing or unclear in the manual; decisions

- **Data path for durations.** The chip has no way to turn a FIFO byte into
  a counter value or a delay (section 13: no arithmetic, counters compare
  only with 0). A bit-serial chain with binary-weighted delays costs one
  clock per bit, a constant overhead. Removing it needs a "v-1" borrow
  chain, which is far over the row budget. So I chose the counter reload
  registers as the data path. The task explicitly allows writing them in
  send().
  - **Unsure:** this makes the host keep pace by polling a counter. I count
    that as flow control, like bench.send() polling STATUS. It is not bit
    timing, but a judge could read it differently.
- **Reload register timing (sections 6 and 9.5).** The manual does not say
  in so many words that a host write to a COUNTER reload register while the
  net runs is safe, or when it lands relative to a `reload` at the same
  edge. I avoid that case: the host writes only after `prog` shows the
  reloads are done.
- **End marker.** I decided to use value 0 as the "stop" marker in finish().
  It is never a legal duration, since values are 50..65535. The single
  start byte in D0 is not a message field either. Both fit in the slack
  words, and I count them as framing, not protocol work.
- **Section 9.5 "COUNTER".** Reads return the current value and writes set
  the reload register. That asymmetry is easy to miss. The table states it,
  but section 6 does not repeat it.
- **pncheck and reloads 0.** With reload values of 0 in the text, pncheck
  explores almost nothing of a net whose reload values come from the host.
  The manual does not mention this. I worked around it by checking variants.
