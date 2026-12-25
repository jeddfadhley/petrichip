# Task: AC '97 controller (AC-link output frames) on Chronium (Round 5)

**Protocol.** Audio Codec '97, AC-link. Spec: Intel "Audio Codec '97" Rev 2.3,
https://www.intel.com/design/chipsets/audio/ac97_r23.pdf (sec. 5.1-5.2 AC-link, 5.2.1.1-5.2.1.4
slots 0-12, "AC Timing Characteristics"). No network: the facts below are what the judge uses.

**Your role.** The AC '97 digital controller: you drive SYNC and SDATA_OUT, the codec drives BIT_CLK.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** BIT_CLK (input) on uio pin 0, driven by the codec: never drive it. SYNC on pin 8 =
uo_out[0]; SDATA_OUT on pin 9 = uo_out[1]. SDATA_IN and RESET# are not used (codec out of reset).

**Settings fixed for this test.** BIT_CLK 12.288 MHz, 48 kHz frames of 256 bits, one codec link.

**One message** = one output frame, a dict: `{"cmd": C, "pcm": P}`. C is `None` or
`{"codec": 0-3, "read": 0/1, "reg": even 0x00-0x7E, "data": 0-0xFFFF}` ("data" only when
read = 0). P is a list of 10 entries for slots 3..12 in order, each `None` (slot not
valid) or a 20-bit value 0-0xFFFFF. Example: `{"cmd": {"codec": 0, "read": 0, "reg": 0x02,
"data": 0x8000}, "pcm": [0x12345, 0xFFFFF, None, None, None, None, None, None, None, None]}`.
**Payload bits:** 12 + 20 per non-None PCM entry; a command adds 10 (codec ID 2, R/W 1,
register 7), a write 16 more. Range: 12 to 238.

**What one message must put on the wire** (sec. 5.2, 5.2.1). Exactly one 256-bit frame per
message, MSB first in every slot: slot 0 (16 bits), then slots 1-12 (20 bits each).
- Slot 0 (TAG): bit 15 = frame valid (1 if a command or any PCM slot is present);
  bits 14..3 = valid flags of slots 1..12 (bit 14 = slot 1, bit 3 = slot 12); bit 2 = 0;
  bits 1-0 = codec ID (0 without a command).
- Slot 1 (command address): bit 19 = 1 read / 0 write, bits 18-12 = reg (7 bits),
  bits 11-0 = 0. Slot 2 (command data): bits 19-4 = data on a write, bits 3-0 = 0;
  all 0 on a read. Primary codec (ID 0): slot 1 flag = 1, slot 2 flag = 1 on a write,
  0 on a read. Secondary codec (ID 1-3): slot 1 and 2 flags are 0, the codec ID
  field addresses the codec; slots 1 and 2 still carry the command as above.
- Slots 3-12: the 20-bit value of that PCM entry, flag = 1; a None entry is flag 0
  and 20 zero bits. With no command, slots 1 and 2 are flag 0 and all zero.
- SYNC goes high one BIT_CLK *before* slot 0 bit 15 (during the previous frame's last
  bit) and stays high for 16 BIT_CLKs; it is low for the remaining 240.
- Frames follow each other back to back (a SYNC rise every 256 BIT_CLKs) from the first
  message to the last; no frames before the first or after the last (SYNC stays low;
  any level before your setup drives the pin is ignored). SDATA_OUT outside frames is free.
- You change SYNC and SDATA_OUT after a rising BIT_CLK edge; the codec samples on the falling edge.

**Timing limits the judge checks** (BIT_CLK edges are counted as the codec sees them).
- Setup and hold to the falling BIT_CLK edge: each at least 10 ns ("AC Timing
  Characteristics", data setup and hold). All edges in the recording lie on 20 ns clock
  boundaries, so SYNC and SDATA_OUT must not change on the clock at which BIT_CLK falls.
- SYNC high for exactly 16 BIT_CLK falling edges per frame (1.3 us; sec. 5.2, SYNC pulse width).
- Frame period exactly 256 BIT_CLKs (20.8 us, 48 kHz; sec. 5.2, SYNC period); one frame per message.

**The other side.** The codec drives BIT_CLK from the first clock to the end: 12.288 MHz
on the 50 MHz grid, a rising edge every 4 or 5 clocks (4.069 on average, the 5s spread
evenly), high for 2 clocks, then low. Nothing else; SDATA_IN is not recorded.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. The whole run may take at most 1,000,000 clocks.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
