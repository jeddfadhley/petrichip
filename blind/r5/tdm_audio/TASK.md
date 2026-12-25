# Task: TDM audio transmitter on Chronium (Round 5)

**Protocol.** TDM (time-division multiplexed) audio: the I2S serial audio bus
extended to many slots per frame. Public spec: I2S bus specification, NXP
UM11732 Rev. 3.0, https://www.nxp.com/docs/en/user-manual/UM11732.pdf
(sections "Serial data", "Word select", "Timing"); the TDM frame form is the
one-bit-delay ("I2S-style", DSP mode A) form used by codec data sheets.
You have no network; the facts below are the ones the judge relies on.

**Your role.** Master transmitter: the chip drives bit clock, frame sync and data.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** Bit clock on 8 = uo_out[0]; frame sync on 9 = uo_out[1]; serial
data on 10 = uo_out[2]. All three are push-pull outputs driven only by the chip.

**Settings fixed for this test.** TDM16: 16 slots of 16 bits = 256 bit clocks
per frame (256 fs). Sample rate 48 kHz, so the nominal bit clock is 12.288 MHz
(T = 81.38 ns). Receiver samples on the rising edge of the bit clock.

**One message.** A list of 1 to 6 frames; one frame is a list of exactly 16
Python ints, the samples of slots 1..16 in order, each signed, -32768..32767.
Example: `[[0, -1, 32767, -32768, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]]`.
**Payload bits of one message:** 16 x 16 x (number of frames) = 256 per frame.

**What one message must put on the wire.**
- Each sample is a 16-bit two's complement word, MSB first (UM11732 "Serial
  data"). Slot 1's word comes first in the frame, then slot 2, ... slot 16,
  with no gaps: 256 bit clocks per frame.
- Frame sync marks the frame start one bit clock early, like I2S word select
  ("Word select": it changes one clock period before the MSB): frame sync is
  high at the rising edge just before the one that samples slot 1's MSB, and
  low at the other rising edges of the frame (a one-bit-clock-wide pulse).
  In a running stream that is the rising edge of the previous frame's last
  bit (slot 16's LSB).
- The frames of one message are back to back, a continuous stream at one
  rate: frame sync every 256 bit clocks, the clock never pauses inside a message.
- Between two messages the bit clock may stop (no rising edges, frame sync low) for any time, or the stream may continue straight into the next message's first frame. A message's last frame ends with the rising edge of its slot 16 LSB. Before the first message the lines idle low.
- Every frame of every message is sent once, in order; nothing else is sent.

**Timing limits the judge checks** (UM11732 "Timing", Fig. 3 and Table 1;
the spec states periods to +-10%).
- Bit clock period T (rising edge to rising edge) within 12.288 MHz +-10%:
  73.2..89.5 ns. At 20 ns per chip clock only 80 ns (4 clocks) fits.
- Clock high time and low time each >= 0.35 T (28.5 ns, i.e. >= 2 clocks).
- Data and frame sync change only after a rising edge (hold >= 0), and are
  valid within 0.8 T after it, giving the receiver setup >= 0.2 T before
  the next rising edge. They must never change on the rising edge itself.
- Within a message, frame syncs exactly 256 bit clocks apart; a clock pause only between messages; as many frames on the wire as in the messages.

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
hand-in; there is no second.
