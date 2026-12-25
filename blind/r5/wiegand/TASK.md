# Task: Wiegand reader interface transmitter on Chronium (Round 5)

**Protocol.** Wiegand reader interface (card reader to access-control panel).
Public spec: SIA AC-01-1996.10, "Access Control Standard Protocol for the 26-Bit
Wiegand Reader Interface", https://www.securityindustry.org (data format and parity;
timing Tpw / Tpi). 34-bit layout: HID Global, "Understanding Card Data Formats",
H10306. Overview: https://en.wikipedia.org/wiki/Wiegand_interface.
You have no network; the facts below are the ones the judge relies on.

**Your role.** The reader (the sending side). The panel only listens.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** DATA0 (D0) on pin 8 = uo_out[0]; DATA1 (D1) on pin 9 = uo_out[1]. Only the reader drives them.

**Settings fixed for this test.** Both lines idle high; a bit is a low pulse
(SIA AC-01, open-collector lines pulled up at the panel). Pulse width 50 us,
pulse interval 2 ms (leading edge to leading edge), as common readers use.

**One message.** A dict `{"format": F, "facility": FC, "card": CN}`:
F = 26: FC 0..255 (8 bits), CN 0..65535 (16 bits);
F = 34: FC 0..65535 (16 bits), CN 0..65535 (16 bits).
Example: `{"format": 26, "facility": 18, "card": 4660}`.
**Payload bits of one message:** FC bits + CN bits (24 or 32).

**What one message must put on the wire.** One frame of F bits, sent first
to last, each bit one pulse: a 0 is a low pulse on D0 only, a 1 a low pulse
on D1 only; never both low at once (SIA AC-01, data transmission).
Bit 1: even parity over the first half of the data bits (bits 2..13 for 26,
bits 2..17 for 34). Then FC, most significant bit first, then CN, most
significant bit first. Last bit: odd parity over the second half of the data
bits (bits 14..25 for 26, bits 18..33 for 34) (SIA AC-01, 26-bit format;
H10306 for 34). Even parity: the parity bit plus its bits hold an even
number of 1s; odd: an odd number. Example: F=26, FC=18, CN=4660 is, first
to last, `1 00010010 0001001000110100 1`.
The spec has no frame delimiter: a panel ends a frame by silence. In this
test both lines stay idle (high) for at least 50 ms between the end of one
frame's last pulse and the next frame's first pulse. Frames go out in
message order, one per message. Both lines must be high from the first
recorded clock (see the manual on pins 8-14 at reset) and after the last frame.

**Timing limits the judge checks.**
- Pulse width Tpw of every pulse: 20 us min, 100 us max (SIA AC-01, timing).
- Pulse interval Tpi, leading edge to leading edge of consecutive pulses in
  a frame (either line): 200 us min, 20 ms max (SIA AC-01, timing).
- Idle between frames: at least 50 ms (this test's setting; any start-to-start
  spacing over 20 ms is taken as a frame boundary and must meet it).
- No clock where D0 and D1 are both low; no line left low at the end.
- Recording capped at 150,000,000 clocks (3 s): the settings above for 10
  messages, with margin. After finish() 50 ms of idle is recorded.

**The other side.** None: the panel never answers.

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
