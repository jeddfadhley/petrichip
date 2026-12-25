# Task: UART (asynchronous start-stop serial) transmitter on Chronium (Round 5)

**Protocol.** Asynchronous start-stop character transmission ("UART", 8N1).
Public specs: ITU-T V.1 (1 = mark, 0 = space), V.4 (start-stop character
structure, bit order), V.14 (start-stop rate range, stop element):
https://www.itu.int/rec/T-REC-V.4, https://www.itu.int/rec/T-REC-V.14.
You have no network; the facts below are the ones the judge relies on.

**Your role.** Transmitter (the DTE's transmit line). Nothing is received.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** TX on pin 8 = `uo_out[0]` (chip-driven only), logic level, not
inverted: mark (binary 1, idle) = high, space (binary 0) = low (V.1).

**Settings fixed for this test.** 115200 bit/s; 8 data bits; no parity;
1 stop element; least significant bit first. Nominal unit interval (bit time)
= 50e6 / 115200 = 434.03 clocks.

**One message.** `send(bench, msg)` gets a `list` of 1 to 32 `int`s, each a
byte 0..255 (any value), sent in list order. Example: `[0x00, 0xFF, 0x55, 0x41]`.
**Payload bits of one message:** 8 x number of bytes (a 32-byte message: 256
bits, so at most 32 + 4 host words).

**What one message must put on the wire.** One character per byte, bytes in
list order, nothing else (no extra characters, no break). Each character
(V.4): one start element (space, 1 unit), then the 8 data bits, bit 0 (LSB)
first, bit 7 last (1 = mark/high, 0 = space/low), then one stop element
(mark). Between characters and between messages the line rests at mark
(idle) for any length of time; characters of one message may follow each
other back to back (next start element right after the stop element).
Before the first start element the line must be at mark (it may be low out
of reset and then raised in setup), and after the last character it stays
at mark.

**Timing limits the judge checks.** For every character, from its start
element's falling edge:
- Bit time (V.14, basic signalling-rate range +1 % / -2.5 % of nominal): there
  must be one unit interval Tb with 429.7 <= Tb <= 445.2 clocks such that
  every level change inside the character (start + 8 data units) lies within
  2 clocks of a whole multiple of Tb after the falling edge. A constant
  divider of 430..445 clocks passes; so does a fractional one within that.
- Stop element (V.4, V.14: at least one unit interval): the line is mark from
  the end of data bit 7 (9 x Tb after the falling edge) for at least 429.7
  clocks (minus 2 clocks of edge slack) before the next start element or the
  end of the recording.
- Idle before the first start element: mark for at least 429.7 clocks
  (a start element must follow a stop element or idle mark, V.4).
- The recording must end at mark.
The whole run must fit in 4,000,000 clocks (wire time at most ~1.7 M).

**The other side.** None: a receiver that only listens; no handshake or replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. After finish() the recording continues for 10,000 more clocks.

**Judging.** The hidden test draws about 12 messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
