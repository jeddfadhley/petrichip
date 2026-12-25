# Task: PWM fan-control transmitter on Chronium (Round 5)

**Protocol.** Pulse-width modulation as used by 4-wire PC fans. Public spec:
Intel, "4-Wire Pulse Width Modulation (PWM) Controlled Fans", Revision 1.3,
September 2005 (Intel/formfactors.org PDF), section "PWM Control Input Signal".
You have no network; the facts below are the ones the judge relies on.

**Your role.** The PWM source (the motherboard side) driving the fan's PWM control input.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** PWM on pin 8 = uo_out[0], driven by the chip only (push-pull logic
level; the fan only listens).

**Settings fixed for this test.** Active-high: duty cycle = time the line is
high / period (spec: a line held high is 100 %, full speed). Frequency: the
spec's target is 25 kHz; any period in the spec's range 21..28 kHz is accepted.

**One message.** A Python dict `{"duty": d, "cycles": n}` with `d` an int
1..99 (duty cycle in percent) and `n` an int 1..100 (number of PWM periods to
send at that duty). Example: `{"duty": 37, "cycles": 5}`.
**Payload bits of one message:** 14 (7 bits of duty + 7 bits of period count).

**What one message must put on the wire.**
- A period runs from one rising edge to the next rising edge. Each of the
  message's `n` periods is high for exactly `d` percent of that period and low
  for the rest (high time / period = d/100 exactly, to the clock; the judge
  measures it to 6 decimal places of a percent).
- Messages follow each other without any gap or extra edge: the rising edge
  that ends the last period of one message is the start of the first period
  of the next message. The signal is a continuous PWM stream from the first
  rising edge to the last.
- Before the first message the line is low (setup leaves it low, no edges).
  The first message starts with a rising edge.
- After the last message the line rises once more (this edge ends the last
  period) and then stays high (100 %, the spec's full-speed state) until the
  end of the recording. No other edges anywhere.
- The judge counts periods: every message gives exactly `n` periods, in message order.

**Timing limits the judge checks.**
- Spec "PWM Control Input Signal", PWM frequency: acceptable operational range
  21 kHz to 28 kHz. Every complete period (rising edge to next rising edge)
  must be 1786..2380 clocks long. The duty/period ratio must still be exact.
- The whole run (setup, all messages, finish) must fit in 10,000,000 clocks;
  the longest test is at most 16 messages of 100 periods.

**The other side.** None. The fan does not reply (its tach output is not used here).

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
