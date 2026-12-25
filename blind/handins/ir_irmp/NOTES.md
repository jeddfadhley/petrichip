# NEC IR transmitter (ir_irmp) on PetriChip feat-safe

## Claimed grade: pass

The net makes all of the signalling: leader, the 32 bits (LSB first), the
inversion of the check byte, the stop burst, the repeat codes and the 108 ms
frame cycle. The host only passes the message's fields.

Host words per message: 5 (limit 8). finish(): 0.
- `COUNTER 5` reload register <- `repeats`
- `D0_FIFO` <- address low byte, address high byte, command
- `D1_FIFO` <- command again (the net sends this copy **inverted**: on channel
  E a register bit of 0 gives the long space and a 1 the short one)

Between messages the host only *reads* (MARK, D0/D1_CFG) and waits for the
net's `IDLE` place, which the net re-enters only when the previous
transmission's 108 ms cycle is over. So the next data frame starts 108 ms plus
host latency (<= about 0.4 ms of polling) after the last start; TASK.md allows
later.

## Resources (nec_tx.pn)

- Places: 25 of 32
- Rows: 36 of 40 (22 delayed of 24 timed slots, 14 immediate of 16)
- Counters: 6 of 8 (b bits, y bytes, lc 9 ms mark, sc 4.5 ms space, cy 108 ms
  cycle, r repeats)
- Channels: 2 of 4 (D0, D1), TX side only
- Pins: pin 8 (uo_out[0]) only

Timing: T = 28125 clocks. Every delay is T or 2T (56250, the largest
multiple of T under 65,536). 9 ms = 8 x 2T counter loop, 4.5 ms = 4 x 2T,
108 ms = 96 x 2T, run by a separate timer thread forked at the edge the
transmission's first mark starts and joined with the end of the transmission.

## pncheck (check_text, feat-safe)

states 14950, dead markings 0, pin waits 36. PASS on 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock
freedom and home-state reachability (home {IDLE}).

## How I checked the waveform

`decode_check.py` (copy of `.tmp/decode.py`) is my own decoder/checker, written from TASK.md: it splits
pin 8 into marks and spaces and checks every duration against +-5 %, checks
32 bits + stop burst per frame, one mark per repeat, the 108 ms start-to-start
spacing (repeat: +-5 %; next frame: >= -5 %), idle-high start (>= 10 ms
before the first leader) and end, and compares the decoded bytes with
A lo, A hi, C, ~C and the repeat count of each message.
Run with `kit/run_handin.py` (fast core) on 8 messages with 14 transmissions
(addresses 0, 0xFFFF, 0xAAAA, 0xCAFE, ...; commands 0, 0xFF, 0x55, 0x80, ...;
repeats 0-3): all OK, host rule OK. One message with one repeat also on
`--core plain` (model.py): identical result.

Measured durations (clocks): bit mark/stop/repeat mark 28125 exact; 0-space
28125 (28127 at byte boundaries); 1-space 84375 (84377 at byte boundaries);
leader mark 450001; leader space 225002; repeat space 112500; repeat
start-to-start 5,400,004 (108.0001 ms). First leader 13 ms after clock 0.
Whole 14-transmission run: 78.9 M clocks (limit 160 M).

## Hard, missing, unclear; decisions

- **Inverted check byte.** The chip has no arithmetic (section 13) and an
  `lsb` shift fills bit 7 from an input pin, and on pins 8-14 the input is
  a different pad (5.1), so the net cannot re-circulate C. I decided the host
  pushes C twice (once per channel) and the net inverts the second copy by
  swapping the bit0/bit1 branches. I read this as "passing the field as
  given", not as a checksum on the host; it is the one judgement call here.
- **Repeat count** is passed through a counter reload register (allowed in
  send()). Because the net reloads `r` at the end of the data frame, the host
  must not write the next message's value before the net is idle: send()
  waits for `IDLE` first (reads are free).
- **Run limit:** `kit/run_handin.py` defaults to `--max 50000000`, while
  TASK.md says 160,000,000; my test with 14 transmissions needed `--max`.
  The judge's 12 transmissions take about 1.35 s (68 M clocks) anyway.
- **10 ms idle before the first leader:** setup() resets with
  `start_high=True` and then runs 600,000 clocks (12 ms) before returning.
- Pins 9-14 drop from high to low when load() writes PIN_OUT; they are not
  used by the protocol (TASK.md: "Nothing else is used").
- finish() returns when the net is back in IDLE, i.e. at the end of the last
  108 ms cycle, a little after the last stop burst; TASK.md says "should".
- Manual: section 3.2/10.2 hop counting was clear and matched the model. One
  unclear point: section 8.2 says a channel `in` pin defaults to pin 0 but
  not whether shifting from an undriven pad matters; for a TX-only channel it
  does not. Section 13's "65,536 clocks" maximum delay vs. section 1's
  "0 to 65,535" DELAY: these agree (after 65535 waits 65,536 clocks) but read
  as contradictory at first.
