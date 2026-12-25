# Task: XY2-100 transmitter on Chronium (Round 5)

**Protocol.** XY2-100, the serial galvanometer (laser scanner) interface. Public spec:
http://www.newson.be/doc.php?id=XY2-100 (GSI Lumonics / General Scanning XY2-100 standard).
Cited as [sig] signals, [clk] clock/frame rate, [edge] clock edges, [sync] SYNC, [frame]
16-bit frame format. You have no network; these are the facts the judge relies on.

**Your role.** The controller: you drive CLOCK, SYNC and one position channel (X) to a galvo servo.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CLOCK on 8 = uo_out[0]; SYNC on 9 = uo_out[1]; DATA (channel X) on 10 = uo_out[2].
Single-ended logic levels (the true side of each RS-422 pair [sig]); no status line is used.

**Settings fixed for this test.** Standard XY2-100 (not the 18-bit "E" variant): 16-bit
position frames only, CLOCK 2 MHz (500 ns per bit), 20 bits per frame, so a frame takes
10 us [clk].

**One message.** An int 0..65535: the 16-bit position word D15..D0 exactly as it goes
on the wire. Example: `40961` (0xA001). Every value, including 0, 0xFFFF, 0x8000 and 0x7FFF, occurs.
**Payload bits of one message:** 16.

**What one message must put on the wire.** Exactly one frame per message, in order [frame]:
- 20 bits: control bits C2 C1 C0 = 0, 0, 1; then D15 down to D0 (MSB first); then
  one parity bit chosen so that the number of ones in all 20 bits is even (even parity).
- Each bit is one CLOCK period: the bit starts with a rising edge of CLOCK, where you
  change DATA and SYNC; CLOCK is high for half the period, then falls (the servo latches
  DATA and SYNC on this falling edge), stays low for half the period, and rises again,
  which ends the bit [edge].
- SYNC is high at the falling edges of bits 1-19 and low at the falling edge of bit 20
  (the parity bit) [sync].
- The rising edge that ends the parity bit must happen (it ends the frame). Frames may
  follow back-to-back (the next frame's bit 1 starts at that rising edge) or CLOCK may
  wait HIGH between frames until the next message arrives; during that high wait DATA
  and SYNC may change. CLOCK must never rest low between frames, and no clock pulses
  other than the 20 per frame may appear.
- Before the first frame CLOCK must make one rising edge (bit 1 begins at a rising edge;
  the uo pins may leave reset high or low) and stay high >= 200 ns. After the last frame
  CLOCK stays high. Pin activity before that first rising edge is not judged.

**Timing limits the judge checks** (measured on the 20 ns sample grid; each measured
interval may be off by one sample, 20 ns, beyond the limits below):
- [clk] Clock period 500 ns +-2 % (490-510 ns), falling-to-falling and rising-to-rising within a frame.
- [clk] Duty 50 % +-10 %: every low phase of every bit and every high phase of bits
  2-20 lasts 200-300 ns. The high phase before bit 1 of a frame is at least 200 ns
  (it may be longer: the wait between frames).
- [edge] DATA and SYNC never change while CLOCK is low (change them at the rising edge
  or later in the high phase), and are stable at least 100 ns before every falling edge.
- [frame]/[sync] Exactly 20 falling CLOCK edges per message, none others.
Note: the spec gives 2 MHz and 50 % duty without tolerances; +-2 % and +-10 % are this test's.

**The other side.** None. The servo only listens; its STATUS return is not used.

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
