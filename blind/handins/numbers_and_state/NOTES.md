# numbers_and_state — 6-bit synchronous parallel bus transmitter

## Grade claimed: pass

The net does all signalling (the data bits on D0..D5, the CLK pulses, their
timing and the end-of-record word 0). The host only passes the message:

- one write of the word count N into counter `w`'s reload register (COUNTER+1),
- the words' 6-bit two's complement patterns (`v & 0x3F`), concatenated LSB
  first (word k bit i = stream bit 6k+i) and cut into ceil(6N/8) bytes,
  pushed into D0_FIFO.

Host words per message: ceil(6N/8) + 1, limit ceil(6N/8) + 4. finish() writes
nothing (it only reads TX-empty and MARK until the net is back in IDLE).

## Resources (feat-safe)

| | used | of |
|---|---|---|
| places | 15 | 32 |
| rows | 22 | 40 |
| delayed rows | 2 (`after SU`, SU = 1) | 24 |
| counters | 2 (b: bits left in the shift register, reload 8; w: words left) | 8 |
| channels | 1 (channel 0, lsb, no pin input used) | 4 |
| pins | 8 (CLK) and 9-14 (D0-D5), all `low` at load | |

## How it works

`IDLE -> START` loads the first byte and reloads b; `START -> S0` reloads w
from the host's count. States S0..S5 each put one bit on Di with
`Di data Q, shift Q, dec b`; when b reaches 0 a self-loop on the same state
loads the next byte (`load` waits for the byte, so a slow host only stretches
the gap between words, which the protocol allows). After D5, `SET -> HI after 1`
raises CLK (data stable 2 clocks before the rise) and decrements w; the next
row drops CLK, then goes back to S0 (w != 0) or to the end-of-record sequence
(w == 0): D0..D5 low two at a time, CLK high, CLK low, IDLE. Padding bits of
the last byte are discarded because every message starts with a fresh load.

## pncheck (check_text, feat-safe)

states 2246, dead markings 0, pin waits 192. PASS: 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock
freedom, home-state reachability (home {IDLE}).

## How I checked the waveform

`check_trace.py` (in this folder) is my decoder written from TASK.md: it
expands the `--trace` file to one sample per clock, requires CLK and D low
from clock 0 until the first word, finds every CLK low->high, decodes D5..D0
as signed 6 bit at that clock, checks the data did not change on the rise
clock (and reports the actual set-up/hold margins), rise-to-rise >= 3 clocks,
bus at 0 with CLK low at the end, and compares the latched list with every
message followed by 0.

- 46 messages (the TASK example, [0], [-1], 16 x 31, 16 x -32, 16 x 0 and 40
  random lengths 1..16) on the default fast core: 429/429 words, min set-up
  2 clocks, min hold 2 clocks, min rise-to-rise 6 clocks, host rule OK.
- 4 messages on `--core plain` (sw/petri/model.py): same result.

## Manual: hard, missing or unclear

- Section 8.6: with 20 undelayed rows, 4 spill into timed slots and outrank
  the others. My net's rows are all mutually exclusive (one token, opposite
  counter guards), so priority does not matter, but I had to check that.
- Section 5.1/9.5: the manual does not say how a host is meant to mark the end
  of a variable-length message within a tight word budget; I chose the
  COUNTER reload register for the length (the task sheet allows writing it in
  send()). Sending one byte per word plus a length would have been 17 words
  for 16 words (limit 16), hence the packing.
- TASK.md "set-up": "must already hold the word one clock earlier" can be read
  as 1 or 2 samples; I gave 2 clocks of set-up (`SU = 1`) and 2 of hold to be
  safe under both readings.
- Decided unsure: packing 6-bit fields across byte boundaries counts as
  "split into bytes as you like" and not as line coding; the length count
  counts as a field of the message.
- Section 7.2 / bench: `bench.send` polls STATUS when the FIFO may be full;
  reads are free, so this is within the rule.
