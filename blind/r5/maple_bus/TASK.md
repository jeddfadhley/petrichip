# Task: Maple bus frame transmitter on Chronium (Round 5)

**Protocol.** SEGA Dreamcast Maple bus (controller/peripheral bus). Public spec: Marcus Comstedt,
"Maple bus wire protocol", http://mc.pp.se/dc/maplewire.html (signals, start/end patterns, bit
transfer, rate) and "Maple bus", http://mc.pp.se/dc/maplebus.html (frame format, addresses,
commands, checksum). You have no network; the facts below are the ones the judge relies on.

**Your role.** The sender of Maple frames (as the console's Maple interface sends a request).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** SDCKA on pin 0 = uio[0]; SDCKB on pin 1 = uio[1]. Both lines are bidirectional on a
real bus and pulled up here: idle level is high. Drive them push-pull or open-drain, as you like.

**Settings fixed for this test.** 2 Mbit/s nominal (bit cell 500 ns), ordinary frames with the
4-pulse start pattern below, sent one after another; no replies are awaited.

**One message.** A dict `{"cmd": int, "dst": int, "src": int, "words": [int, ...]}`:
`cmd` command code 0..255 (the spec's signed 8-bit code; 0xFF..0xFB are the negative codes),
`dst` recipient AP and `src` sender AP 0..255 (bits 7-6 port, bit 5 main peripheral, bits 4-0
sub-peripherals; port<<6 alone is the host), `words` 0..255 data words, each 0..0xFFFFFFFF.
Example: `{"cmd": 9, "dst": 0x20, "src": 0x00, "words": [0x01000000]}`.
**Payload bits of one message:** 32 x (1 + len(words)) (header word + data words).

**What one message must put on the wire** (maplewire; maplebus "frame format"):
1. Start pattern: SDCKA falls while SDCKB is high; SDCKB pulses low 4 times; SDCKA rises.
2. The bit stream, continuous, without pauses: bit n is clocked by a falling edge of SDCKA
   (n even, n = 0 first) or SDCKB (n odd); the *other* line holds the bit value (high = 1) at
   that fall. After clocking, a line becomes the data line for the next bit, and the line that
   held data must be high again before it falls as the next clock.
3. The bytes, each most significant bit first: the header word, then each data word, each
   32-bit word most significant byte first. Header word = number of data words << 24 |
   src << 16 | dst << 8 | cmd, so the wire order is: length, src, dst, cmd.
4. Checksum: one byte, the XOR of every byte of the header and data words.
5. End pattern: SDCKB low (it clocked the last bit), SDCKA pulses low twice, then SDCKB rises.
6. Both lines idle high until the next frame's start pattern. Frames are sent in message order.

**Timing limits the judge checks.**
- Bit rate (maplewire, ~2 Mbit/s): from each clocking fall to the next one, from the first
  bit of the length byte to the last bit of the checksum, 400 to 600 ns (500 ns +-20 %).
- Setup, hold and pulse width (maplewire, bit transfer and start/end patterns: the receiver
  samples the data line on the clock line's fall): no edge on either line within 100 ns of any
  falling edge on either line (in the start/end patterns, data and idle too). Rising edges may
  coincide with each other.
- The spec gives no tolerance figures; these numbers are this test's fixed reading of it.

**The other side.** None: no device replies, nothing else drives the lines.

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
