# Task: digital caliper (24-bit "Chinese scale") transmitter on Chronium (Round 5)

**Protocol.** The 24-bit clock+data serial output of cheap generic digital
calipers and linear scales (not Mitutoyo Digimatic). Public spec [S]: ShumaTech, "Chinese Scales",
http://www.shumatech.com/support/chinese_scales.htm, section "24-bit protocol"
(word, bit order, clock, packet rate, fast mode). You have no network; the facts below are the ones the judge relies on.

**Your role.** The caliper (the scale): it drives both lines; the reader only listens.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CLK on pin 8 = uo_out[0]; DATA on pin 9 = uo_out[1]. Push-pull
outputs, logic levels as a reader sees them after level shifting (1 = high).

**Settings fixed for this test.** 24-bit protocol, fast mode (one packet about
every 20 ms), bit clock about 13 us per bit (~77 kHz), CLK idles low between
packets, DATA is read by the reader on each CLK rising edge.

**One message.** A dict `{"counts": int, "negative": 0 or 1, "inch": 0 or 1}`:
counts 0..65535 is the magnitude of the reading, in units of 0.01 mm when
inch = 0 and 0.0005 in when inch = 1; negative = 1 means the reading is
negative. Example: `{"counts": 12345, "negative": 1, "inch": 0}` is -123.45 mm.
**Payload bits of one message:** 22 (20-bit magnitude field + sign + unit).

**What one message must put on the wire.** Exactly one packet per message, in
the order given, no other packets. A packet ([S] 24-bit protocol) is 24 CLK
pulses (CLK low -> high -> low), one data bit per pulse, least significant bit
first. The 24-bit word:
- bits 0-19: magnitude in counts (here counts < 65536, so bits 16-19 are 0);
- bit 20: sign, 1 = negative;
- bits 21-22: 0;
- bit 23: unit, 1 = inch (0.0005 in per count), 0 = mm (0.01 mm per count).

For each bit, set DATA while CLK is low, then raise CLK; the reader samples DATA
at the rising edge. Keep DATA steady until CLK falls again. After the 24th
pulse CLK stays low (idle) until the next packet.

**Timing limits the judge checks** (all from [S] 24-bit protocol and fast
mode; the spec gives only approximate figures, the bands below are the
tolerances the judge uses):
- CLK is low at the start of the recording and between packets.
- Clock period inside a packet (rising edge to next rising edge): 10-16 us (nominal ~13 us).
- Every CLK high phase 3-13 us; every CLK low phase inside a packet at least 3 us.
- DATA stable from 2 us before each CLK rising edge until that pulse's falling
  edge (it may change on the same clock as the falling edge, or later).
- Any CLK pause of 1 ms or more ends a packet; each packet has exactly 24 pulses.
- Packet start to next packet start (first rising edge to first rising edge):
  at least 18 ms (fast mode ~20 ms). Aim for 20 ms.
- The whole recording (setup, 12 messages, finish) must fit in 30,000,000 clocks (0.6 s).

**The other side.** None: the reader never drives a line.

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
