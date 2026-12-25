# Task: clock-to-output delay (timing jitter) test pattern on PetriChip (Round 5)

**Protocol.** Clock-to-output delay / timing-jitter test pattern: a reference
clock and a resulting signal that follows it after a programmed delay. There is
no wire-protocol standard; the terms are those of IEEE Std 181-2011
(Transitions, Pulses and Related Waveforms, §3 definitions: transition, period,
pulse duration, delay between transitions) and JEDEC JESD65B (propagation delay
t_PLH / t_PHL, rising-to-rising and falling-to-falling). https://standards.ieee.org/ieee/181/4705/
The exact waveform below is this test's definition. You have no network.

**Your role.** The pattern generator: the chip drives both lines.

**Chip clock.** 50 MHz (one clock = 20 ns). All times below are in chip clocks and exact.

**Pins.** CLK (reference clock) on 8 = uo_out[0]; SIG (resulting signal) on
9 = uo_out[1]. Both push-pull outputs, idle low. Both must be low on the first
recorded clock and at the end of the trace.

**Settings fixed for this test.** Delay measured from the CLK rising edge to the
SIG rising edge (t_PLH). Reference clock periods from the standard decades
5 MHz, 1 MHz, 100 kHz, 10 kHz, 1 kHz, 100 Hz, 50 % duty cycle.

**One message.** A dict `{"period": P, "delays": [d0, d1, ...]}` of ints, in chip
clocks. P is one of 10, 50, 500, 5000, 50000, 500000. 1 to 8 delays, each
1 <= d <= P/2 - 1 (so up to 249,999). Example: `{"period": 50, "delays": [1, 24, 13]}`.
**Payload bits of one message:** 20 bits per number: 20 x (1 + number of delays).

**What one message must put on the wire.** One burst of len(delays) CLK cycles:
- Reference clock (IEEE 181 period / pulse duration): cycle i starts with a CLK
  rising edge; CLK is high exactly P/2 clocks, then low; within a burst the next
  rising edge comes exactly P clocks after the previous one.
- Resulting signal (JESD65B t_PLH = t_PHL): in cycle i, SIG is CLK delayed by
  d_i: SIG rises exactly d_i clocks after that CLK rising edge and falls exactly
  d_i clocks after that CLK falling edge. Exactly one SIG pulse per CLK cycle.
- Messages go out in order, one burst each; no other edges on CLK or SIG.

**Timing limits the judge checks.** All exact, in chip clocks (a digital generator
counting 20 ns clocks has no tolerance to spend):
1. CLK high time = P/2 in every cycle (50 % duty, IEEE 181 pulse duration).
2. CLK period = P between consecutive rising edges inside a burst (IEEE 181 period).
3. SIG rising edge = CLK rising edge + d_i; SIG falling edge = CLK falling edge + d_i (JESD65B).
4. Between messages: both lines low; the first CLK rising edge of the next burst
   comes no sooner than P (of the burst just ended) after its last CLK rising
   edge. Longer gaps of any length are fine (the clock is gated, not free-running).
5. Number of CLK and SIG rising and falling edges = total number of delays.

**The other side.** None; the chip drives both lines and nothing replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
your net, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire, i.e. after
the last SIG falling edge). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by your net. The whole run must fit in 12,000,000 clocks.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
