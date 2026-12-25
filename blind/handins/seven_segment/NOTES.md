# seven_segment on PetriChip (feat-safe)

## Grade claimed: **pass**

The host pushes the message byte as given (one host word per message, limit 5)
into D0's TX FIFO; finish() uses only reads (0 words). The net does all the
signalling: decoding the bits, switching all eight lines on one clock, the show
time and the blank gap.

## The net (`seven_segment.pn`)

- Pins: segment a..g on uio pins 0..6, DP on uio pin 7, all declared `high`
  (driven high = dark). Lit = driven `low`.
- Flow: `IDLE -> S0` loads the byte. `S0..S7` decode it, one bit per clock,
  lsb first: when the end bit is 1 the place `Bk` gets a token. `S7` marks `GO`.
  On the next edge the rows `Bk -> - when GO do SEGk low` fire together, so every
  lit segment goes low on one clock (unlit lines just stay high).
  `GO -> X0 X1 X2 X3 after SHOW-1` then forks four rows that each drive two
  lines high, all on one clock. They join (`W0 W1 W2 W3 -> IDLE after GAP-1`)
  before the next byte may be taken.
- Timing (50 MHz): show = SHOW = 56,250 clocks (1.125 ms, the middle of
  50,000..62,500). Blank between messages >= GAP + decode = 13,010 clocks
  measured (min 12,500). Longer if the host is late; there is no maximum.
- Sizes: **places 26** (of 32), **rows 31** (of 40), **delayed rows 2**
  (of 24), **counters 0**, **channels 1** (D0, lsb, TX FIFO only).
- Robustness-only additions: `not Bk` on each decode bit1 row and the
  4-way join. With real timing they never change anything (each Bk is used up
  one clock after GO, and GO lasts 56,250 clocks), but without them pncheck,
  which lets delays be anything, found false-alarm paths (OVERFLOW on Bk,
  PINCLASH between a late Bk row and an X row).

## pncheck (check_text, PRESETS["feat-safe"])

```
states 6656, dead markings 0, pin waits 2304
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {IDLE}
```

## How I checked the waveform

`check_trace.py` (in this folder) is my own decoder written from TASK.md: it
reads a `run_handin.py --trace` file, keeps uio bits 0-7, and requires blank
(0xFF) at clock 0 and at the end, only blank/pattern states, every pattern
entered from blank and left to blank in a single change, show time in
50,000..62,500, blank >= 12,500, and the shown patterns (line value inverted)
equal to the messages in order. Runs on the default (C) core:

- 14 messages incl. 0x86, 128 twice, 1, 255, a repeated 0x3F, digit patterns;
- 14 random messages; a single 255; 14 one-hot/0x55/0xAA/128 x3/0x7F.

All OK: show 56,250 clocks each, min blank 13,010, 14 messages end at clock
~1,006,400 (limit 4,950,000), host rule OK, 1 host word per send, 0 in finish.
The single-message run gives the identical trace on `--core plain`
(model.py). No glitch at load: the trace is 0xFF from clock 0 (pins float
with pull-ups, then load writes PIN_OUT before PIN_OE).

## Hard / unclear in the manual, and decisions

- §3.6/§8 limit a row to 2 pin actions, so switching 8 lines "on the same
  clock" needs several rows firing on one edge; the manual says all ready rows
  fire together (§3.4) but has no worked example of a wide parallel output.
  I decided to decode into places and use read arcs on one shared `GO` place
  (§3.3: read arcs do not conflict).
- §9.3: pncheck ignores delays, so a net that is safe only because of timing
  fails; I added structural guards rather than accept a documented false alarm.
- §9.5: `MARK` is split into two registers (places 0-15, 16-31); finish()
  reads both (place W0 is index 22).
- Decided: idle lines are driven high (not released to the pull-up), so the
  blank does not depend on the pull-up; TASK.md says both count as dark.
- Decided: messages arriving while the FIFO is full: send() polls STATUS
  (free reads) until there is room; at most 4 bytes wait in the FIFO.
