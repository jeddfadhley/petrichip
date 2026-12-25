# Task: PJDL transmitter on PetriChip (Round 5)

**Protocol.** PJDL, the Padded Jittering Data Link of PJON (single-wire
"SoftwareBitBang" link). Public spec: https://www.pjon.org/PJDL-specification-v4.1.php
(PJDL v4.1: Communication modes, Medium access control, Byte transmission,
Synchronization, Frame transmission, Synchronous response). You have no
network; the facts below are the ones the judge relies on.

**Your role.** The transmitting device. Nobody else drives the wire.
**Chip clock.** 50 MHz (one clock = 20 ns). Net timing must be right at this clock.

**Pins.** The PJDL data line on pin 8 = `uo_out[0]` (chip-driven only). Its
idle level is LOW (spec: the medium is pulled down when idle). Pin 8 starts
LOW after reset, or HIGH after reset(start_high=True) (manual section 5.3): setup() must have it low.

**Settings fixed for this test.** Communication mode 1 (the standard mode):
data bit 44 us (2200 clocks), pad bit 116 us (5800 clocks). Logic 1 = high.

**One message.** One PJDL frame's content: a Python `list` of 1 to 255 ints,
each 0..255. Send exactly these bytes, in order, as one frame: add nothing
(no PJON header, length or CRC; the bytes are already the whole frame), drop
nothing. No synchronous response is requested. Example: `[0x01, 0xFF, 0x00, 0x5A]`.
**Payload bits of one message:** 8 x number of bytes.

**What one message must put on the wire.**
- Sync pad (Byte transmission / Synchronization): a pad bit (high, 116 us)
  followed by one low data bit (44 us).
- Byte (Byte transmission): a sync pad, then the 8 data bits,
  least significant bit first, 44 us each (high = 1, low = 0).
- Frame (Frame transmission): the frame initializer, three sync pads in a row,
  then every byte of the message, back to back with no pause between them
  (a byte's pad starts right where the previous byte's last data bit ends,
  even if both are high). After the last data bit the line goes low and
  stays low. No synchronous-response wait (no short pulses after the frame).
- Medium access control: before every frame (the first one included) the line
  must have been low for at least one byte time, 512 us (pad + 9 data bits).

**Timing limits the judge checks.**
1. Bit times (Communication modes, mode 1; Byte/Frame transmission): every
   edge of a frame, measured from the most recent sync pad's falling edge
   (the receiver's synchronization point; the first pad from its own rising
   edge), must be within +-5% of its nominal distance (e.g. a data bit edge
   k x 44 us after it; the next pad's falling edge 160 us or 512 us after).
   Every pad bit whose rising edge is visible: 116 us +-5%.
2. Idle before each frame (Medium access control): line low >= 512 us,
   counted from the end of the previous frame's last data bit (or from the
   start of the recording / setup()'s falling edge for the first frame).
3. No other edges: nothing on the line between frames or after the last one.
4. The whole run, setup to the end of finish(), within 54,000,000 clocks
   (1.08 s); the judge then records 2 ms more of idle line.

**The other side.** None. No device answers; do not wait for any reply.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
your net, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by your net.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
