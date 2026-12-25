# Task: 7-segment LED display driver on Chronium (Round 5)

**Protocol.** Direct drive of one 7-segment LED digit with decimal point (one
wire per segment, no multiplexing). There is no formal standard; the sources are
https://en.wikipedia.org/wiki/Seven-segment_display ("Concept and visual
structure": segments a-g and DP; "Implementations": common anode / common
cathode; the hexadecimal-encoding tables: the "gfedcba" bit order) and any
common-anode LED digit datasheet (e.g. Kingbright SA52-11, internal circuit
diagram). You have no network; the facts below are the ones the judge relies on.

**Your role.** The display driver: the chip drives all eight segment lines.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** Segment a on uio pin 0, b on 1, c on 2, d on 3, e on 4, f on 5,
g on 6, decimal point (DP) on uio pin 7. uio pins are pulled up when not driven.
(The eight lines do not fit on uo_out[0..6], which has only seven pins.)

**Settings fixed for this test.** Common-anode display: the common anode is tied
high, so a segment is lit while its line is LOW and dark while its line is high
(driven high or released to the pull-up). Segment names as on Wikipedia: a top,
b upper right, c lower right, d bottom, e lower left, f upper left, g middle.

**One message.** An `int` 1..255, the segment pattern to show: bit i (i = 0..6)
set = segment a..g lit (bit 0 = a, bit 6 = g), bit 7 set = DP lit. Any pattern
may occur, including ones that are not a character of any font, DP alone
(128) and the same pattern twice in a row. 0 does not occur.
Example: `0x86` lights b, c and DP: a one with its decimal point.
**Payload bits of one message:** 8 (seven segment bits and the DP bit).

**What one message must put on the wire.**
- From power-up until the first message, between messages and after the last
  one, the display is blank: all eight lines high. It must not light any segment
  during setup.
- Each message is shown by switching all eight lines from blank to its pattern
  on the same clock, holding them steady, then switching all eight back to blank
  on the same clock. No other line states may appear: segments switched on
  different clocks show as extra characters and fail.
- Messages are shown in the order send() receives them, each exactly once.
  Two equal messages in a row are shown twice, with the blank between them.

**Timing limits the judge checks** (this test's display settings; no public
spec fixes display timing):
- show time of each message (pattern steady): at least 1.000 ms and at most
  1.250 ms (50,000 to 62,500 clocks);
- blank between two messages: at least 0.250 ms (12,500 clocks); no maximum,
  but the whole run, from reset through finish(), must stay under 99 ms (the
  judge stops at 5,000,000 clocks = 100 ms; there are at most 14 messages);
- the display is blank at the start of the recording and after the last message.

**The other side.** None: the display only receives. Nothing replies.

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
