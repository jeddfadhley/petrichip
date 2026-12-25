# Task: DALI forward-frame transmitter on Chronium (Round 5)

**Protocol.** DALI, Digital Addressable Lighting Interface. Public spec:
IEC 62386-101:2014 (edition 2.0, "General requirements - System components"),
clause 8 (bit encoding, frames, bit timing, stop condition, settling time), and
IEC 62386-102:2014 clause 7 (address byte forms). https://webstore.iec.ch
(IEC 62386-101), overview at https://www.dali-alliance.org. No network: the facts below are what the judge relies on.

**Your role.** Application controller (bus master): you send 16-bit forward frames, receive nothing.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** The DALI transmit line, at logic level, on pin 8 = uo_out[0]
(only the chip drives it). High = bus idle (bus voltage present), low = bus
pulled low (active). The line must idle high between frames; setup() must set
it high. (The output may be low from reset until setup() sets it high; that
is ignored if it ends before the first frame.)

**Settings fixed for this test.** 1200 bit/s (half-bit 416.67 us), bi-phase, 16-bit forward frames, idle high.

**One message.** A dict `{"address": a, "data": d}`, both ints 0..255: the
first byte (address byte: short address 0AAAAAAS, group 100GGGGS, broadcast
1111111S, broadcast unaddressed 1111110S or a special command 101CCCC1 /
110CCCC1) and the second byte (opcode, arc power level or data). Any value
0..255 may appear; send both bytes exactly as given, do not interpret them.
Example: `{"address": 254, "data": 128}` (broadcast arc power 128).
**Payload bits of one message:** 16 (8 per byte).

**What one message must put on the wire.** One forward frame
(101:2014 clause 8): a start bit (logical 1), then the address byte, then the
data byte, each most significant bit first: 17 bits, then the stop condition
(line idle high). Bi-phase coding: every bit is two half-bits of opposite
level; logical 1 = low half then high half (rising edge mid-bit), logical 0 =
high half then low half (falling edge mid-bit). So between two equal bits
there is an edge at the bit boundary, between unequal bits there is none.
Messages go out in the order send() receives them, one frame each.

**Timing limits the judge checks.** Measured between edges of pin 8:
- Bit timing, transmitter (101:2014 clause 8, transmitter bit timing):
  every level inside a frame lasts a half-bit, 400.0 to 433.3 us, or a
  double half-bit (two equal half-bits), 800.0 to 866.7 us.
- Stop condition (101:2014 clause 8): at least 2.4 ms of idle (high) before
  the first frame's start bit and after the last frame's last edge.
- Settling time between forward frames (101:2014 clause 8, settling time,
  priority 1 the shortest): at least 13.5 ms from the last edge of one frame
  to the first (falling) edge of the next. Longer is allowed.
- A high level longer than 1.0 ms ends a frame; a low level longer than
  866.7 us anywhere after the first frame starts is a timing error.

**The other side.** None. No device answers; do not wait for any reply.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. The whole run, including idle, must fit in 50,000,000 clocks
(1.0 s) for 12 messages.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
