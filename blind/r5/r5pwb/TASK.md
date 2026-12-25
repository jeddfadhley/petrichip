# Task: PWB transmitter on Chronium (Round 5)

**Protocol.** PWB, pulse-width bytes (a made-up practice protocol). Public
spec: spec/SPEC.md (sections 1-5). You have no network; the facts below are
the ones the judge relies on.

**Your role.** The transmitter (the only side; nothing replies).

**Chip clock.** 50 MHz (one clock = 20 ns; 1 us = 50 clocks). Firmware timing
must be right at this clock.

**Pins.** DATA on pin 8 = uo_out[0], push-pull output, driven only by the
chip (section 1). No other pins are used.

**Settings fixed for this test.** None beyond the spec: one wire, idle low,
the nominal pulse widths of section 2.

**One message.** A Python list of 1 to 16 ints, each 0..255: the data bytes
of one frame, in order (section 3). Example: `[0x80, 0x01, 0xFF]`.
Messages range over the whole space: 1 and 16 bytes, all-zero and all-one
bytes, random values.
**Payload bits of one message:** 8 x number of bytes.

**What one message must put on the wire.** One frame per message, frames in
message order (section 3):
- DATA idles low (section 1), including before the first frame.
- A start pulse: high 40 us (section 2).
- Then every byte in order, each as 8 bits, most significant bit first
  (section 3). Bit 0 = high 10 us, bit 1 = high 20 us (section 2).
- Every high pulse is followed by low 10 us before the next pulse of the
  same frame (section 2), i.e. start, low, bit, low, bit, ... , last bit.
- After the last bit's falling edge DATA stays low at least 150 us before
  the next frame's start pulse (section 4). After the last message, DATA
  must stay low; the recording continues 200 us after finish() returns, so
  finish() should return once the last frame's last falling edge is out.

**Timing limits the judge checks** (transmitter tolerances, inclusive):
- Start pulse high 35..45 us (section 2: 40 +- 5 us).
- Bit 0 high 8..12 us; bit 1 high 18..22 us (section 2: +- 2 us).
- Low between pulses of a frame 8..12 us (section 2: 10 +- 2 us).
- Low between frames (last falling edge to next start's rising edge)
  at least 150 us; no upper limit (section 4).
- At least 150 us low after the last frame to the end of the recording
  (section 4), and DATA low at the start and end of the recording
  (section 1).
- Any high pulse of another width, or a pulse that is not where the frame
  structure puts it, fails.
The receiver windows of section 5 are wider; meeting them is not enough.

**The other side.** None. Nothing drives DATA but the chip.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. The whole run may take at most 10,000,000 clocks (200 ms).

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
