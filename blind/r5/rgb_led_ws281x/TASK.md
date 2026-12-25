# Task: WS2812B RGB LED string transmitter on Chronium (Round 5)

**Protocol.** Worldsemi WS2812B single-wire RGB LED data (800 kbit/s NRZ
pulse-width code). Public spec: https://cdn-shop.adafruit.com/datasheets/WS2812B.pdf
(Worldsemi WS2812B datasheet, 800 kHz version: "Data transfer time",
"Sequence chart", "Cascade method", "Data transmission method",
"Composition of 24bit data"). You have no network; the facts below are the
ones the judge relies on.

**Your role.** The controller driving DIN of the first LED of a string.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** DIN on pin 8 = uo_out[0] (push-pull output, only the chip drives it).
It must be low from the start of the trace (idle level is low) and between frames.

**Settings fixed for this test.** WS2812B timing (not WS2811 400 kHz);
colour order on the wire G, R, B; 8 bits per colour, MSB first.

**One message.** One frame for the string: a Python list of 1 to 64 pixels,
each a list `[r, g, b]` of ints 0..255 (pixel 0 is the first LED).
Example: `[[255, 0, 0], [0, 128, 1], [18, 52, 86]]`.
**Payload bits of one message:** 24 x number of pixels.

**What one message must put on the wire.**
- Every pixel, in list order, as 24 bits: G7..G0, then R7..R0, then
  B7..B0, most significant bit first ("Composition of 24bit data").
  Pixel 0 first: each LED keeps the first 24 bits and passes on the rest
  ("Cascade method", "Data transmission method").
- Each bit is a high pulse then a low pulse; the high time says 0 or 1
  ("Sequence chart"). The bits of a frame follow each other without pauses.
- After the frame's last bit: RESET, DIN low for more than 50 us, which
  latches the frame. One frame plus RESET per message, in order; the last
  message too must be followed by its RESET. Any longer idle low between
  messages is fine.

**Timing limits the judge checks** ("Data transfer time" table; 20 ns clocks).
- 0 code: T0H 0.40 us +-150 ns (250..550 ns), T0L 0.85 us +-150 ns (700..1000 ns).
- 1 code: T1H 0.80 us +-150 ns (650..950 ns), T1L 0.45 us +-150 ns (300..600 ns).
- The low time of a frame's last bit merges into RESET and is not checked.
- RESET: low above 50 us (at least 2501 clocks). Inside a frame any low
  longer than 1.0 us is a fault (it is neither a bit's TL nor a RESET).
- Exactly 24 x pixels bits between consecutive RESETs, one frame per message.

**The other side.** None: the LEDs never drive DIN.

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
