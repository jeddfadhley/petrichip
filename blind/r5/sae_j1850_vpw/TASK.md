# Task: SAE J1850 VPW transmitter on Chronium (Round 5)

**Protocol.** SAE J1850 Class B Data Communications Network Interface,
Variable Pulse Width (VPW) variant, as used by GM Class 2 and OBD-II.
Public spec: https://www.sae.org/standards/content/j1850_201510/ (SAE J1850;
sections used: VPW symbol definitions and the VPW symbol timing table Tv1-Tv6;
frame format (SOF, header, data, CRC, EOF); consolidated 3-byte header;
CRC definition; maximum frame length). You have no network; the facts below
are the ones the judge relies on.

**Your role.** The transmitting node (no other transmitter: no arbitration, no in-frame response).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** Bus line on pin 8 = uo_out[0], push-pull, driven only by the chip.
Passive = low (0), active = high (1); passive from reset.

**Settings fixed for this test.** 1x speed, 10.4 kbit/s nominal (the normal
VPW speed; no 4x). 3-byte header. CRC on every frame. No in-frame response.

**One message.** A list of 4 to 11 ints, each 0..255: three header bytes
(priority/type, target address, source address), then 1 to 8 data bytes.
The CRC is not in the message; the chip must append it. Example:
`[0x68, 0x6A, 0xF1, 0x09, 0x02]`. Any byte value may occur.
**Payload bits of one message:** 8 x number of ints in the list.

**What one message must put on the wire** (one frame per message, in order):
1. SOF: active for Tv3.
2. The message bytes in list order, then one CRC byte. Each byte MSB first.
3. Every bit is one symbol; symbols alternate passive / active, the first bit
   after SOF being passive. Passive short = 0, passive long = 1,
   active short = 1, active long = 0 (VPW symbol definitions). A frame
   therefore always ends with an active symbol, then the line goes passive.
4. CRC (J1850 CRC definition): CRC-8, polynomial x^8+x^4+x^3+x^2+1 (0x1D),
   register preset to 0xFF, computed MSB first over all header and data bytes,
   and transmitted inverted (ones' complement). Check: ASCII "123456789" -> 0x4B.
5. Then the line stays passive: EOF, and at least IFS before the next SOF.
A frame is at most 12 bytes from header through CRC (frame format).

**Timing limits the judge checks** (VPW symbol timing table, transmitter
values for 1x; every time measured between edges of pin 8):
- Tv1 short symbol (passive 0 / active 1): 62 to 66 µs (nominal 64).
- Tv2 long symbol (passive 1 / active 0): 126 to 130 µs (nominal 128).
- Tv3 SOF (active): 198 to 202 µs (nominal 200).
- Tv5 EOF: after the last frame, passive at least 278 µs (nominal 280) and to the end.
- Tv6 IFS: passive at least 298 µs (nominal 300) between the end of one frame
  and the next SOF, and also from the start of the recording (reset) to the
  first SOF (a node starts only on an idle bus). No upper limit on gaps.
- No other pulses: every passive or active time inside a frame must be a
  valid symbol, no glitches; exactly 8 symbols per byte, one frame per message.

**The other side.** None. Nothing replies; nothing else drives the line.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. The whole run may take at most 20,000,000 clocks (0.4 s).

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
