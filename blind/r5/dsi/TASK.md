# Task: DSI transmitter on Chronium (Round 5)

**Protocol.** DSI, Digital Serial Interface (Tridonic, 1991), the one-byte
dimming-level bus that DALI grew out of. Public sources: Tridonic's DSI technical
description (bus, frame, bit coding); IEC 60929 Annex E / IEC 62386-101 ed.1
(the DALI physical layer inherited from DSI: bi-phase coding, bit timing,
tolerance, stop bits). DSI's own document is not freely published; where a
detail differs between sources, this sheet fixes it for the test.
You have no network; the facts below are the ones the judge relies on.

**Your role.** The controller: it sends level frames to the lamp gear. One-way.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** DSI bus level on pin 8 = uo_out[0] (high = idle, low = bus pulled low). No other pins.

**Settings fixed for this test.** 1200 Bd bi-phase: half-bit (Te) 833.33 us
= 41,666.7 clocks, bit 1666.7 us (600 bit/s). Pin level = bus level (idle high).
No addressing (DSI has none: one controller output per channel).

**One message.** `send(bench, msg)` receives one Python `int` 0..255: the
8-bit level byte. Example: `200`. 10-16 messages, extremes included.
**Payload bits of one message:** 8.

**What one message must put on the wire.** One frame (DSI frame format;
bi-phase coding as IEC 60929 Annex E):
- 9 bit cells, each 2 half-bits: a start bit, then the 8 level bits, most
  significant bit first.
- A bit's value is the bus level in the second half of its cell: 1 = low in
  the first half, high in the second (rising edge mid-cell); 0 = high then
  low (falling edge mid-cell). There is always an edge mid-cell; there is an
  edge on a cell boundary only when two neighbouring bits are equal.
- The start bit is a 0: its first half is high (same as idle), so the first
  falling edge of a frame is the middle of the start bit.
- Stop bits: after the last level bit's cell, the bus stays high for at least
  2 bit times (4 half-bits) before the next frame's start bit cell begins.
- Every message gives exactly one frame, in order; nothing else on the pin.
- The pin may be low at power-up; it must be high (idle) for at least 2 bit
  times before the first start bit cell, and stay high after the last frame.

**Timing limits the judge checks.**
- Bit timing (IEC 60929 Annex E bit timing tolerance, +-10 %): every
  half-bit level run 750.0-916.7 us (37,500-45,833 clocks); every run of two
  half-bits without an edge (between two mid-cell edges) 1500-1833 us
  (75,000-91,667 clocks). Any other run length inside a frame fails.
- Stop bits (frame format): idle high from the end of a frame's last cell to
  the start of the next start-bit cell >= 4 half-bits -10 % (3.0 ms,
  150,000 clocks); same before the first frame and after the last.
Longer idle between frames is allowed. Whole test: at most 40,000,000
clocks; after finish() returns, 300,000 idle clocks are recorded.

**The other side.** None: lamp gear never answers on DSI.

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
