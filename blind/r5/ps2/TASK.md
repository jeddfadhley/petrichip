# Task: PS/2 device-to-host transmitter on Chronium (Round 5)

**Protocol.** PS/2 keyboard/mouse interface, device-to-host direction. Public spec: IBM
*Personal System/2 Hardware Interface Technical Reference* (keyboard / auxiliary device
sections), as summarised in Adam Chapweske, *The PS/2 Mouse/Keyboard Protocol* (2003),
http://www.burtonsys.com/ps2_chapweske.htm, sections "The PS/2 Interface",
"Communication: General Description", "Bus States", "Device-to-Host Communication"
(and its timing table T1-T4). You have no network; the facts below are the ones the judge relies on.

**Your role.** The device (keyboard or mouse): you generate the clock and send bytes to the host.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** Clock on pin 0 = uio[0]; Data on pin 1 = uio[1]. Both are open-collector lines
("The PS/2 Interface"): pulled up, high when nobody drives them. Drive a line low or
release it; never hold the bus low when idle. The host side is passive in this test.

**Settings fixed for this test.** 11-bit frames, odd parity, LSB first; clock 10-16.7 kHz
(any rate inside the limits below; e.g. 12.5 kHz).

**One message.** A Python list of 1 to 8 ints, each 0..255: one device packet (e.g. a
scan-code sequence or a mouse movement packet), bytes in sending order. Every value
0..255 and every length 1..8 can occur. Example: `[0xE0, 0xF0, 0x7C]`.
**Payload bits of one message:** 8 x number of bytes.

**What one message must put on the wire.** Each byte is one frame ("Device-to-Host
Communication"), bytes in list order, messages in call order:
start bit 0, then 8 data bits least significant first, then a parity bit making the 9
bits (data + parity) contain an odd number of 1s, then a stop bit 1 (Data released).
That is 11 clock pulses per frame. The device sets Data while Clock is high; the host
reads Data on the falling Clock edge, so Data must be stable while Clock is low. The
start bit: Data falls while Clock is high, then the first Clock pulse follows. After the
11th pulse Clock goes high and stays high; Data stays high. Between frames (inside a
message and between messages) both lines are high (idle, "Bus States").

**Timing limits the judge checks** (from "Device-to-Host Communication" timing table and
"Communication: General Description"; 1 us = 50 clocks):
- Clock low (T3): 30..50 us for every pulse. Clock high between pulses of a frame (T4): 30..50 us.
- Clock period, falling edge to falling edge: 60..100 us (10..16.7 kHz).
- T1, a Data transition to the next falling Clock edge: 5..25 us. This includes the start
  bit's falling Data edge before the first pulse.
- T2, a rising Clock edge to the Data transition that follows it: at least 5 us.
  Data changes at most once per Clock-high phase, never while Clock is low and never on a Clock edge.
- Before the device starts a frame (the start bit's Data edge), Clock must have been
  high for at least 50 us: since the previous frame's last rising Clock edge, and since
  the start of the recording for the first frame.
- Start bit 0, odd parity, stop bit 1, Data high after the stop bit; no Clock pulses
  outside frames; exactly one frame per byte; the bus idle (both high) at the end.
- No upper limit on the idle time between frames.

**The other side.** The host never inhibits (never pulls Clock or Data low) and sends
nothing; there are no replies or acknowledges in this direction.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. The whole run may take at most 25,000,000 clocks.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
