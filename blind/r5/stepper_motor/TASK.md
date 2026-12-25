# Task: STEP/DIR stepper-motor transmitter on Chronium (Round 5)

**Protocol.** The STEP/DIR (step and direction) interface of stepper-motor
drivers. Public spec: TI DRV8825 datasheet, SLVSA73F
(https://www.ti.com/lit/ds/symlink/drv8825.pdf), sections 7.6 "Timing
Requirements" (with its STEP/DIR timing figure) and 8.3 "Feature Description"
(indexer: STEP and DIR inputs). You have no network; the facts below are the
ones the judge relies on.

**Your role.** The motion controller (indexer host) that drives STEP and DIR
into the driver.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** STEP on pin 8 = uo_out[0]; DIR on pin 9 = uo_out[1]. Both are
push-pull outputs driven only by the chip. STEP idles low.

**Settings fixed for this test.** One step per STEP rising edge (DRV8825 8.3:
each rising edge on STEP advances the indexer one step). DIR high = positive
direction (position counts up), DIR low = negative (counts down). Nominal step
rate 100 kHz (one step every 10 us); any rate up to the 250 kHz limit below
is allowed, but the whole run is cut off at about 2.5x the time the messages
take at 100 kHz, so do not go much slower.

**One message.** A Python `int`: a relative move, in steps. Its sign is the
direction, its magnitude the number of steps: -1023..-1 or 1..1023 (never 0).
Example: `-37` (37 steps in the negative direction), then `1023`.
**Payload bits of one message:** 11 (sign + 10-bit magnitude).

**What one message must put on the wire.** Exactly |n| STEP pulses (low to
high to low), with DIR at the level of the move's sign around every rising
edge. Moves follow each other in order with no extra pulses before, between
or after them; the position the judge tracks starts at 0 and is the running
sum of all moves. The pause between moves (and between pulses) is free, as
long as the limits below hold. Change DIR only while STEP is low and far
enough from a rising edge (setup/hold below). After the last message, leave
STEP low.

**Timing limits the judge checks** (DRV8825 SLVSA73F section 7.6, at every pulse):
- STEP high time t_WH(STEP) >= 1.9 us (95 clocks).
- STEP low time t_WL(STEP) >= 1.9 us (95 clocks), between pulses.
- Step frequency f_STEP <= 250 kHz: rising edge to next rising edge >= 4 us (200 clocks).
- DIR setup t_SU(STEP): DIR must not change within 650 ns before a STEP rising edge.
- DIR hold t_H(STEP): DIR must not change within 650 ns after a STEP rising edge.
- Every pulse counts (8.3): the number of rising edges must equal the sum of
  |n|, and each one must have the DIR level of its move.

**The other side.** None. The driver only listens; nothing replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
