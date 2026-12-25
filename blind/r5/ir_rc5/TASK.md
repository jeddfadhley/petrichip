# Task: Philips RC-5 infrared remote control transmitter on Chronium (Round 5)

**Protocol.** Philips RC-5 infrared remote control code, extended command set.
Public spec: Philips SAA3010 "Infrared remote control transmitter (RC-5)" data
sheet (frame format, bit time, repetition time) and
https://www.sbprojects.net/knowledge/ir/rc5.php (RC-5 and extended RC-5).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The remote control (transmitter). You produce the line an IR
receiver module outputs after demodulation, not the LED drive.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.
**Pins.** IR line on pin 8 = uo_out[0], driven by the chip only.

**Settings fixed for this test.** Demodulated, active-low: low = carrier burst,
high = no burst (idle); no 36 kHz carrier on the pin. Extended RC-5 (commands
0-127). Bit time 1.778 ms (64 periods of 36 kHz; half a bit = 888.9 us).

**One message.** A dict `{"address": 0-31, "command": 0-127, "toggle": 0 or 1}`:
one RC-5 frame. Example: `{"address": 5, "command": 53, "toggle": 1}`.
**Payload bits of one message:** 13 (5 address + 7 command + 1 toggle).

**What one message must put on the wire.** One 14-bit frame, in this order
(SAA3010 frame format; sbprojects "Protocol"): S1 = 1; S2 = the inverse of
command bit 6 (1 for commands 0-63, 0 for 64-127: sbprojects "Extended RC-5");
the toggle bit = `toggle` as given; address bits 4..0, MSB first; command
bits 5..0, MSB first.
Bi-phase (Manchester) coding, one bit time per bit: a logical 1 is no burst in
the first half and a burst in the second half; a 0 is a burst in the first half
and none in the second (sbprojects "Modulation"). On this active-low pin:
1 = high then low, 0 = low then high; every bit has an edge in its middle.
After the last bit the line returns to idle high. Send the messages in the
order given, one frame each, nothing else on the pin (no repeat frames, no
glitches).

**Timing limits the judge checks.**
- Bit time 1.778 ms: every interval between two edges of a frame is 888.9 us
  or 1777.8 us (as the bits demand), each within +-5 % (SAA3010 bit time;
  sbprojects "bit time of 1.778 ms").
- Frame repetition 64 bit times = 113.778 ms (SAA3010 frame repetition time;
  sbprojects "repeated every 114 ms"): the middles of S1 of consecutive frames
  are at least 113.778 ms -5 % = 108.09 ms apart. Longer gaps are fine.
- Before the first frame the line is idle high for at least 50 bit times
  = 88.9 ms -5 % = 84.44 ms, from when the line first goes high to the start
  of S1 (the idle one frame period leaves between frames). The pin's low
  level from reset until your setup() drives it high is ignored.
- After the last frame the line stays high; its last edge must be on the pin
  before finish() returns or within 5 ms after.
- Besides timing, the judge checks every bit of every frame: S1, S2, toggle,
  address and command exactly as above.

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
hand-in; there is no second. The whole run (8 messages) may take 120 M clocks.
