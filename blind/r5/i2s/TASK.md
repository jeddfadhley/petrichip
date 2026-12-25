# Task: I²S transmitter on Chronium (Round 5)

**Protocol.** I²S, Inter-IC Sound bus, Philips standard format. Public spec:
https://www.nxp.com/docs/en/user-manual/UM11732.pdf (Philips "I2S bus
specification", Feb 1986, rev. June 5 1996; sections "Basic interface
design" (serial data, word select), "Timing" with Fig. 3 and its examples).
You have no network; the facts below are the ones the judge relies on.

**Your role.** Transmitter and clock master: the chip drives SCK, WS and SD.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** SCK 8 = uo_out[0]; WS 9 = uo_out[1]; SD 10 = uo_out[2] (outputs).

**Settings fixed for this test.** Audio frame rate fs = 48 kHz, 64 SCK periods
per stereo frame, 32-bit words: SCK nominal 3.072 MHz (T = 325.5 ns).
Philips I²S format (not left- or right-justified).

**One message.** A block of 1 to 8 stereo frames: a Python list of
`[left, right]` pairs, each a signed 32-bit integer (-2147483648 ..
2147483647; extremes are tested). Example: `[[-2147483648, 2147483647], [0, -1]]`.
**Payload bits of one message:** 64 x number of frames.

**What must be on the wire** (Basic interface design).
- SD: each sample as a 32-bit two's-complement word, MSB first, one bit per
  SCK period, latched by the receiver on the rising edge of SCK.
- WS: low = left, high = right. Every frame is the left word, then the right
  word. WS changes one SCK period before the MSB of a word, so the period
  carrying a word's LSB already shows the next word's WS level.
- All messages form one stream, in order. It starts with one SCK period with
  WS low before the MSB of the very first left word (SD there is a don't-care).
  After the last right word of each message comes its LSB period with WS
  already low; that period is the WS lead of the next message's first word,
  so no extra period is added before later messages.
- Exactly 1 + 64 x (frames in all messages) rising SCK edges in total: no
  idle or silent frames. SCK may stop only between messages (and at the
  end), and it rests low while stopped. WS and SD hold their level.

**Timing limits the judge checks** (Timing, Fig. 3: transmitter as clock
master; the example states them against the shortest period, T = 0.9 x
325.5 = 293.0 ns):
- SCK period (rising to rising, inside a message): 3.072 MHz +-10 %, i.e.
  293.0 to 358.1 ns (15, 16 or 17 clocks; periods may vary within that).
- SCK high time tHC and low time tLC each >= 0.35 T = 102.5 ns (6 clocks),
  every cycle, including around pauses.
- Hold thtr >= 0: WS and SD never change on the clock on which SCK rises.
- Delay tdtr <= 0.8 T = 234.4 ns: every WS/SD change comes at most 11
  clocks after the preceding rising SCK edge. After a pause, a change must
  come at least 0.2 T = 58.6 ns (3 clocks) before the next rising edge.
- SCK returns low after the last bit. The judge checks both channels' data.

**The other side.** A receiver only; it never drives anything.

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
