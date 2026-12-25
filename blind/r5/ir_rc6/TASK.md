# Task: Philips RC-6 (mode 0) infrared remote transmitter on Chronium (Round 5)

**Protocol.** Philips RC-6 infrared remote-control protocol, mode 0. Public spec:
https://www.sbprojects.net/knowledge/ir/rc6.php (SB-Projects, "Philips RC-6 Protocol":
sections Modulation, Protocol, Mode 0). Frame repetition time from the Philips RC-6
spec as quoted publicly (e.g. https://en.wikipedia.org/wiki/RC-6).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The remote control (transmitter).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** IR envelope on pin 8 = uo_out[0], driven only by the chip. No other pins used.

**Settings fixed for this test.** Mode 0 (mb2..mb0 = 000), 36 kHz carrier timing:
unit t = 16 carrier periods = 444.44 us = 22222.2 clocks (Modulation). The pin carries
the *envelope*, not the carrier: high = mark (carrier on), low = space (carrier off).
The line idles low before, between and after frames.

**One message.** A dict `{"address": a, "command": c, "toggle": g}` with a, c integers
0..255 and g 0 or 1. Example: `{"address": 0, "command": 12, "toggle": 1}`.
Messages are key presses in order; a held key appears as the same message repeated.
Send the toggle bit exactly as given.
**Payload bits of one message:** 17 (8 address + 8 command + 1 toggle).

**What one message must put on the wire** (Protocol, Mode 0). One frame:
1. Leader: mark 6t, then space 2t.
2. Start bit: value 1.
3. Mode bits mb2, mb1, mb0: 0, 0, 0.
4. Trailer bit = the toggle bit, **double length** (each half 2t).
5. Address (control) 8 bits, most significant bit first.
6. Command (information) 8 bits, most significant bit first.

Bit coding (bi-phase): every normal bit is 2t; a 1 is mark t then space t, a 0 is
space t then mark t (the opposite phase of RC-5). The trailer bit is the same with 2t
halves. Adjacent equal half bits join into one longer mark or space. A frame is 52t
(23.1 ms) from leader start to the end of the last bit.

**Timing limits the judge checks.**
- Every mark and space of a frame lasts its nominal whole number of t (leader 6t
  and 2t, half bits t, trailer halves 2t, joined halves their sum), each within +-10%
  (Modulation, Protocol; tolerance is the examiner's, the source gives nominal values).
- Signal-free time after each frame (end of last bit to the next leader): at least 6t
  = 2.666 ms, -10% (Mode 0).
- Frame repetition: successive frames start at least 240t = 106.7 ms apart, -10%
  (RC-6 frame repetition time). Later is allowed.
- Exactly one frame per message, in order; nothing else on the pin.

**The other side.** None (one-way infrared link; no replies).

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
