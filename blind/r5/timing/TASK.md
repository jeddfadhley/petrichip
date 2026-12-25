# Task: infrared pulse/space (LIRC raw timing) transmitter on Chronium (Round 5)

**Protocol.** Raw infrared timing as LIRC sends it: a train of pulses and
spaces, each given as a duration in microseconds. Public spec: Linux kernel
documentation, https://www.kernel.org/doc/html/latest/userspace-api/media/rc/lirc-dev-intro.html
("LIRC modes", LIRC_MODE_PULSE) and lirc-write.html (write() in pulse mode),
plus lircd.conf(5) (the per-remote "gap" parameter). You have no network;
the facts below are the ones the judge relies on.

**Your role.** The transmitter: you drive the IR emitter line.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** IR line on pin 8 = uo_out[0], driven only by the chip (push-pull).

**Settings fixed for this test.** No carrier: the pin carries the envelope
(the modulator, if any, is outside the chip). Pulse = emitter on = pin
**high**; space and gap = emitter off = pin **low**. Idle = low.
Durations in whole microseconds (1 us = 50 clocks).

**One message.** A dict `{"durations": [p0, s0, p1, s1, ..., pN], "gap": g}`.
`durations` is a pulse/space sequence as LIRC_MODE_PULSE defines it: an odd
number of values (1 to 81 here), starting and ending with a pulse, pulses
and spaces alternating. `gap` is the trailing space of lircd.conf's "gap".
Every value is an int from 50 to 65535 (us). All messages of one test
together last at most 300 ms (durations plus gaps).
Example: `{"durations": [9000, 2250, 562], "gap": 9500}` (an NEC repeat code).
**Payload bits of one message:** 16 x (len(durations) + 1): each value is a
16-bit unsigned number of microseconds.

**What one message must put on the wire.** (lirc-dev-intro "LIRC modes";
lircd.conf(5) "gap")
- p0: the line high for exactly p0 us, then low for s0 us, then high for
  p1 us, ..., then high for pN us; then low for `gap` us.
- The next message's first pulse starts exactly when the gap ends: the
  whole test is one continuous pulse/space train, every edge placed by the
  durations. No extra edges, no glitches, no pause between messages other
  than the gap.
- Before the first pulse of the first message the line is low (any time
  for setup). After the last message's last pulse the line stays low until
  the end of the recording (its gap is not timed, nothing follows it).

**Timing limits the judge checks.** (lirc-write: every value is a duration
in microseconds; at 50 MHz each is a whole number of clocks)
- Every high and every low between the first and the last edge lasts
  **exactly** value x 50 clocks (no tolerance: 0 clocks), in message order:
  pulses high, spaces and gaps low.
- The line is low before the first pulse and after the last pulse (polarity).
- The whole run (setup, all messages, finish) fits in 35,000,000 clocks.

**The other side.** None: the receiver only listens.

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
