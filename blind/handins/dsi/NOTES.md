# DSI transmitter on PetriChip (feat-safe)

## Grade claimed: pass

The net makes all of the signalling: the start bit, the bi-phase coding, the
bit timing and the stop/idle time. The host's only job in `send()` is to
push the level byte into D0's TX FIFO. That is 1 host word per message
(limit 5). `bench.send` only reads STATUS while the FIFO is full, and reads
are free. `finish()` writes nothing. It reads D0_CFG and MARK until the FIFO
is empty and the net is back in `IDLE`, which means the last frame and its
stop time are on the wire.

## Resources

- Places: 6 (INIT, IDLE, S1, H1, H2, STOP)
- Rows: 9 in total. 6 are delayed (slots 0-5): S1->H2, H2->H1 x2, H1->H2,
  H2->STOP and STOP->STOP. 3 are immediate (slots 24-26): INIT->STOP,
  IDLE->S1 and STOP->IDLE.
- Counters: 2. `n` (0) counts the level bits, reload 8. `m` (1) counts the
  stop half-bits, reload 4.
- Channels: 1. D0, `msb`, so the end bit is bit 7 and the MSB goes first.
- Pins: pin 8 (uo_out[0]) only, declared `high`. setup() calls
  `reset(start_high=True)`, so the bus is high from clock 0.

## How it works

TE = 41,667 clocks, the nearest whole number to 41,666.7. Every half-bit is
one delayed row with `after TE-1`. No immediate hop sits inside a frame, so
every half-bit lasts exactly TE.

- The `IDLE -> S1` row loads the byte and reloads n. This edge is the start
  of the start-bit cell, whose first half is high, the same as idle.
- `S1 -> H2` drives the pin low: the second half of the start bit (a 0).
- At the end of each cell's second half, `H2 -> H1` branches on `D0 bit1` or
  `D0 bit0` and drives the first half of the next bit to NOT bit.
- `H1 -> H2` does `BUS data D0, shift D0, dec n`: the second half equals
  the bit.
- When n == 0, `H2 -> STOP` drives the pin high and reloads m. `STOP` then
  loops 4 times TE, and `STOP -> IDLE` hands over to the next byte.
- `INIT -> STOP` at power-up gives 4 TE of idle before the first frame.
- Frame period: 22 TE, plus 2 clocks of hops, about 18.3 ms. 16 messages
  take about 15.2 M clocks, under the 40 M limit.

## pncheck (check_text, PRESETS["feat-safe"])

states 25, dead markings 0, pin waits 9. Every check PASSes: 1-safety, pin
driver exclusion, counter-action exclusion, channel-action exclusion,
deadlock freedom, and home `{IDLE}`. I declared `home {IDLE}` because INIT is
a one-time power-up place. With the default home, INIT, the home check
FAILs, as expected.

## How I checked the waveform

I ran `kit/run_handin.py dsi .tmp/m1.json --preset feat-safe --trace
.tmp/t.txt --tail 300000` with 16 messages: 200, 0, 255, 1, 128, 85, 170,
127, 254, 0, 0, 255, 255, 15, 240, 37. The extremes, repeats and
alternating patterns are in that list. The host rule was OK, with 1 write
per send.

I wrote my own checker from TASK.md, `.tmp/decode.py`. It does these steps:

- It finds each frame by its first falling edge after an idle-high run, the
  middle of the start bit.
- It samples the pin in the middle of each of the 17 half-bits that follow.
- It checks for an edge in the middle of every cell.
- It decodes each bit from the second half of its cell, MSB first.
- It checks every run inside a frame against 37,500-45,833 or
  75,000-91,667 clocks.
- It measures the idle time from the end of each frame's last cell to the
  start of the next start-bit cell (the falling edge minus TE).

Result:

- The bytes decoded equal the bytes sent.
- The only run lengths inside frames are 41,667 and 83,334.
- Idle gaps between frames are 166,679 clocks (at least 150,000 needed).
- The gap before the first frame is 216,010 clocks, with the pin high from
  clock 0.
- The gap after the last frame, tail included, is 468,672 clocks, with no
  edges.
- There are no errors.

The load's PIN_OUT write keeps pin 8 high, so there is no glitch.

A second run of 10 messages (255, 8 random bytes, 0) also decoded
correctly, with the same run lengths and gaps. On that run my checker first
flagged the final rising edge of the last frame (its last bit is 0). The
cause was the checker's own frame-end estimate, which used the fractional
TE. The net was fine. With the tolerance fixed, there were no errors on
either run.

## Hard, missing or unclear; decisions

- §13 and §1: a delay is at most 65,535. TE fits, but the 4-half-bit stop
  time does not, so I used a counter loop (§6).
- §3.5: there is no "inverted data" pin action. I made the first half of
  each cell NOT bit by branching on `bit1` and `bit0`, using the "branch on
  the next data bit" pattern of §11. Combining a counter guard and a data
  guard in one row is allowed (§8.3), but no example shows it. It assembled
  and behaved as expected.
- The start of the start-bit cell can't be seen on the wire, because its
  first half is high like idle. I took it to be TE before the first falling
  edge, and the stop time meets 4 TE (166,668) with margin above the
  150,000 limit.
- I rounded TE to 41,667. The 0.3-clock error per half-bit is far inside
  ±10 %.
- Pins 9-14 go from high (start_high) to low when load() writes PIN_OUT
  (§5.3). TASK.md uses only pin 8, so I left them alone. A judge that
  watched pins 9-14 might notice.
- I couldn't read the RTL. I relied on the statement that the model matches
  the RTL on every clock, and the net uses no host-side features that differ
  (§9.7).
