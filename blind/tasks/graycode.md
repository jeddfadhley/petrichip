# Task: quadrature (2-bit Gray code) encoder output on PetriChip (Round 5)

**Protocol.** Incremental rotary encoder, 2-channel quadrature output (A/B),
which is the 2-bit Gray code. Sources: F. Gray, "Pulse code communication",
US patent 2,632,058 (1953), https://patents.google.com/patent/US2632058A
(reflected binary code); Broadcom (Avago) HEDS-5500/5540 encoder datasheet,
https://www.broadcom.com ("Definitions": count, state, state width,
direction; "Absolute maximum ratings": count frequency). You have no network; the facts below are the ones the judge relies on.

**Your role.** The encoder: you drive A and B; a counter reads them.

**Chip clock.** 50 MHz (one clock = 20 ns). Net timing must be right at this clock.

**Pins.** A on pin 8 = uo_out[0]; B on pin 9 = uo_out[1]. Push-pull, 1 = high.
Other pins are not watched.

**Settings fixed for this test.** 2 channels, one count per edge of A or B
(4 counts per A/B cycle). Nominal count rate 50,000 counts/s (20 µs per
state, e.g. a 500-cycle encoder at 1500 rpm). Positive = A leads B.

**One message.** A Python `int`, nonzero, -255..+255: one move of the
encoder by that many counts; the sign is the direction. Example: `-37`.
Moves are relative and accumulate: the position starts at 0 and is never reset.
**Payload bits of one message:** 9 (sign + 8-bit count).

**What one message must put on the wire.**
- (A, B) cycles through the Gray sequence (Gray patent; HEDS "Definitions").
  For each +1 count: 00 -> 10 -> 11 -> 01 -> 00 -> ... (written A,B; A rises
  first, so A leads B by 90°). For each -1 count, the same sequence backwards
  (00 -> 01 -> 11 -> 10 -> 00). State = position mod 4.
- A move of n counts is exactly n edges, each of A or of B, never both.
- A direction change continues from the current state (e.g. at 11, +1 then
  -1 is 11 -> 01 -> 11).
- Between moves the encoder rests: lines hold the current state. There is no
  framing, no start or end marker, no gap requirement beyond the state width.
- Before the first move the encoder rests at position 0: A = B = low (they
  start low after reset, unless setup() calls reset(start_high=True): manual section 5.3) and must not move until the first count.
- After the last message the lines must hold the final position's state.

**Timing limits the judge checks.**
1. A and B never change on the same clock (Gray code: one bit per step).
2. State width: every state — the time from any edge of A or B to the next
   edge of A or B, also across the rest between moves — lasts at least 10 µs
   (500 clocks): count frequency at most 100 kHz (HEDS absolute max ratings).
   Aim for the nominal 20 µs; the limit is a minimum only.
3. The recording starts at A = B = low and ends in the state of the final
   position (sum of all messages, mod 4, as above).
4. The whole recording, setup to finish, fits in 12,000,000 clocks (240 ms);
   at the nominal rate all moves together take at most about 82 ms.

**The other side.** A counter that only listens. No replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
your net, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by your net.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
