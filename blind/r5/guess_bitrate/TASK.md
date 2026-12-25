# Task: MIDI-rate asynchronous serial (UART 8N1, 31250 baud) transmitter on Chronium (Round 5)

**Protocol.** Asynchronous start-stop serial (UART) at the MIDI 1.0 rate and frame.
Public spec: MIDI 1.0 Detailed Specification, document version 4.2 (MIDI Manufacturers
Association), https://midi.org/midi-1-0-detailed-specification , section "Hardware"
(MIDI electrical specification). You have no network; the facts below are the ones the judge relies on.

**Your role.** The transmitter (MIDI OUT side, logic level).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** Serial data on uio pin 0 (uio[0]). A pull-up holds it high while the chip does
not drive it; drive it push-pull or open-drain as you like. Nothing else drives it.

**Settings fixed for this test.** 31250 baud (Hardware: "31.25 (+/- 1%) Kbaud"), so one
bit = 32 us = exactly **1600 clocks**. 1 start bit, 8 data bits, no parity, 1 stop bit
(Hardware: "a start bit, 8 data bits (D0 to D7), and a stop bit"; 10 bits = 320 us per byte).
Logic level: idle / stop = 1 (high), start = 0 (Hardware: "Current ON is a logical 0").

**One message.** A Python list of 1 to 8 ints, each 0..255: raw bytes, sent in list order,
as they are (no MIDI interpretation, no running status, nothing added). Example: `[248, 240, 252]`.
**Payload bits of one message:** 8 x number of bytes.

**What one message must put on the wire.** One character per byte, bytes in order, messages
in the order send() receives them. Each character (Hardware): start bit (0) for one bit
time, then D0 (least significant bit) first up to D7, one bit time each, then the stop bit
(1) for at least one bit time. Between characters and between messages the line stays at
1 for any time you like (the spec sets no limit; zero extra idle is allowed). The line must
be 1 from the very first recorded clock until the first start bit (power-up included) and
must never pulse low outside a character.

**Timing limits the judge checks** (all from MIDI 1.0, "Hardware").
- Line at 1 (idle) at the start of the recording.
- Bit rate 31250 baud +/- 1 %: inside a character, every edge lies k bit times after the
  start bit's falling edge (k = 1..9), within 1 % of k x 1600 clocks.
- Stop bit: bit cell 9 is 1, and the next start bit begins no earlier than 10 bit times
  (-1 %) after the previous start bit.
- The last character's stop bit is complete before the recording ends.
- The judge also measures your bit rate exactly from the recording of the whole
  run and expects exactly 31250 baud: make every bit cell exactly 1600 clocks (the chip
  clock divides it exactly), not merely within 1 %.

**The other side.** None: a receiver only listens.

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
