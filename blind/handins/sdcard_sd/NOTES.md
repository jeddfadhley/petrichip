# sdcard_sd: SD-mode command line host on PetriChip (feat-safe)

## Claimed grade: **pass**

The host passes only the message fields: the command index as one byte, then the
32-bit argument as 4 bytes, MSB first, into D0's TX FIFO. That is **5 host words
per message** (limit 9) and 0 in finish(). Everything else is done by the net
`sdcmd.pn`: CLK, the start bit, the transmission bit, the bit timing, **CRC7**,
the end bit, releasing CMD, and clocking the card's answer. send() then polls
(reads only) until the net is idle again before it returns.

## Resources (feat-safe: 32 places, 40 rows, 24 timed, 8 counters, 4 channels)

- Places: 30 (clock 5, transmitter states 9, CRC register + feedback 8, shift chain 8)
- Rows: 39 of 40. Delayed rows: 2 (the CLK generator). Everything else is immediate.
- Counters: 3. `n` = bits left in the byte (reload 8), `k` = CRC bits left (reload 7),
  `w` = answer/power-up wait in CLK cycles (reload 230).
- Channels: 1 (D0, msb first, `in CMD`; its shift input is never used).
- Pins: CLK = pin 8 (uo_out[0]), push-pull, starts low. CMD = pin 0 (uio[0]),
  `z` (released, pulled up) except while the net sends its own 48-bit token, where it is
  driven push-pull. No other pin is touched. Pins 8-14 start low (no `reset(start_high)`).

## How the net works

- **CLK**: `HI -> LO WORK after H-1` drops CLK and hands a WORK token to the
  transmitter; `LO -> LO2 after H-3`, then `LO2 WDONE -> HI` raises CLK once the
  transmitter has returned WDONE (it always has: its work takes at most ~10 clocks).
  The period is exactly 127 clocks (393.7 kHz), continuous, also while idle.
- **One WORK per CLK cycle.** All CMD changes happen 1-10 clocks after a falling
  CLK edge, so at least 60 clocks away from any rising edge.
- **States**: SINIT -> SWAIT (230 cycles CMD high: power-up, at least 74 cycles) -> SIDLE ->
  (byte in FIFO) start bit 0 -> STRANS: transmission bit 1, two shifts skip
  the two unused top bits of the index byte -> SDATA: 38 bits; at each byte end the
  next byte is loaded, and after the 5th byte `D empty` switches to SCRC -> 7 CRC bits ->
  SEND: end bit 1 -> SREL: release CMD on the next falling edge -> SWAIT: 230 more cycles
  -> SIDLE.
- **CRC7** is a Galois register in places C6..C0 (token = 1). Per bit:
  f = d xor c6 (four entry rows that branch on `D bit1/bit0` and on C6), then a
  sequential top-down shift chain P5..PF, two rows per bit (token there or not) and
  four for c3 = c2 xor f: c = (c << 1) xor 0x09·f. The start and transmission bits are
  fixed, so the start row puts the register straight at 0x09 (C3, C0). In the CRC phase
  the entry rows send c6 and use f = 0, so the same chain shifts the CRC out MSB
  first and leaves the register at 0 for the next message (pncheck proves 1-safety of this).
- **Card's answer**: the net does not decode the answer. It just keeps CLK running for 230
  cycles after the end bit with CMD released: the longest case (N_CR = 64 plus a
  136-bit R2) still leaves 39 cycles (measured) before the next start bit (N_RC, N_CC >= 8) and at least 8 cycles after the last answer. CMD0 and
  tokens the card ignores get the same window.

## pncheck (check_text on PRESETS["feat-safe"])

```
states 27146, dead markings 0, pin waits 1154
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {HI SIDLE} reachable from every state
```

## How I checked the waveform

`.tmp/check.py` runs the hand-in through `blindkit.run` (the same host-word rule as
`kit/run_handin.py`), with my own **card model** on uio[0] (samples CMD on rising CLK,
checks start/transmission/end bits and CRC7, answers 48 or 136 bits after a falling edge
with N_CR random in 2..64, exactly 5 for CMD2, or forced to 2 or 64). It records CLK, CMD and
the chip's CMD drive bit on every clock and checks, from TASK.md:
- each token, sampled on rising CLK, equals 0,1,index,arg,CRC7,1 with CRC7 from my own
  reference (checked against the known values 0x95 for CMD0, 0x87 for CMD8 0x1AA, 0x65 for CMD55);
- every period is at least 125 clocks (it is 127 throughout); CMD never changes in a clock where CLK rises
  (the closest it gets is 60 clocks);
- the first start bit is at clock 79,692 (1.59 ms), after 238 high CMD cycles;
- the chip never drives CMD at a rising edge outside its own tokens, and not during answers;
- the gap before every token is at least 8 cycles (smallest seen: 39, with N_CR = 64 every time),
  and at least 8 cycles follow the last answer.
Runs: 12+15x3+20x3+30x2+10 random messages (all 7 commands), no errors; the card model accepted every token.
I also compared `run_handin.py --core plain` with the default fast core: identical traces.

## Hard, missing or unclear in the manual; decisions

- **CRC with no arithmetic** (sec. 13 "no checksums"): the manual has no pattern for a
  register shift. I first wrote the x^3 tap on the wrong bit (c4 instead of c3); my
  CRC reference check caught it. A pattern for "shift a register held in places" in sec. 11
  would help. pncheck would flag a parallel shift (all bits at once) as a 1-safety FAIL,
  because its steps are any subset of enabled rows (pncheck.py docstring, not in sec. 9.3),
  so I used a sequential chain. The manual could say this.
- Rows are tight (39/40); a 17th immediate row spills into timed slots (sec. 8.6). My
  net doesn't depend on priority (every choice is decided by its guards) so that's harmless here.
- Sec. 7.2: `empty` is used to find the end of the message. That is safe only because
  send() waits (reads only) until the net is idle before returning, so the next message's
  bytes cannot be in the FIFO yet. The 5th byte goes in as soon as the start bit's `load`
  frees a slot (bench.send polls STATUS). It is needed about 32 CLK cycles (~4,000 clocks) later;
  a host write takes ~200 clocks.
- Decided: push-pull drive of CMD during the token (TASK allows driving during our token), released
  on the first falling edge after the end bit. The card can drive at the earliest one cycle later (N_CR >= 2).
- Decided: the answer is not decoded; a fixed 230-cycle window covers the longest answer.
  If the judge's card answered later than N_CR = 64 (outside the spec), the window would still
  hold up to about N_CR = 95 for R2 before N_RC dropped below 8.
- Not tested: the RTL itself (not available here); the kit says its model matches the RTL on every clock.
  My card model is mine, not the judge's.
