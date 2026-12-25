# Task: USB Power Delivery (BMC physical layer) transmitter on Chronium (Round 5)

**Protocol.** USB Power Delivery, BMC signalling on CC. Public spec: https://www.usb.org/document-library/usb-power-delivery
(USB PD Rev 3.1; Rev 2.0/3.0 are the same here): ch. 5 Physical Layer (5.3, 5.5, 5.6, 5.8), 6.2.1.1 Message Header.
You have no network; the facts below are the ones the judge relies on.

**Your role.** Physical-layer transmitter: each message becomes one SOP packet on CC. Nothing is received.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CC on pin 8 = uo_out[0], as a logic level; only the chip drives it. Low = idle.

**Settings fixed for this test.** 300 kbit/s BMC, SOP packets only (no SOP'/SOP''), no Hard/Cable Reset,
no extended messages, no retries (no GoodCRC is expected back).

**One message.** A dict `{"header": h, "data": [d0, d1, ...]}`: `h` is the 16-bit Message Header (6.2.1.1),
sent as given; its Number of Data Objects field (bits 14..12) equals `len(data)`, 0..7; each `d` is a 32-bit
Data Object, 0..0xFFFFFFFF. Control messages have no data. 10-14 messages per test, any mix of sizes.
Example: `{"header": 0x2161, "data": [0x0001912C, 0xFFFFFFFF]}`.
**Payload bits of one message:** 16 + 32 x len(data).

**What one message must put on the wire.**
- Field order (5.6): Preamble, SOP, Header, Data Objects in list order, CRC, EOP.
- Preamble (5.6.1.1): 64 bits 0,1,0,1,...,0,1 (starts with 0, ends with 1), not 4b5b coded.
- Everything after it is 4b5b symbols (5.3, Table 5-1). Codes below are written b4..b0; **b0 is sent first**:
  0=11110 1=01001 2=10100 3=10101 4=01010 5=01011 6=01110 7=01111 8=10010 9=10011
  A=10110 B=10111 C=11010 D=11011 E=11100 F=11101; Sync-1=11000 Sync-2=10001 EOP=01101.
- SOP (5.6.1.2.1): Sync-1, Sync-1, Sync-1, Sync-2.
- Bit order (5.5): every field least significant nibble first (header: bits 3..0 first, then 7..4, ...;
  each Data Object and the CRC: 8 nibbles, bits 3..0 first).
- CRC (5.6.2): CRC-32 of IEEE 802.3 (polynomial 0x04C11DB7, preset 0xFFFFFFFF, reflected, final complement;
  CRC of ASCII "123456789" = 0xCBF43926) over the Header then the Data Objects, bytes little-endian
  (header low byte first). Sent as a 32-bit field, least significant nibble first.
- EOP (5.6.1.3): one EOP symbol ends the packet.
- BMC (5.8.1): every bit cell begins with a transition; a 1 has a second transition in the middle of the
  cell, a 0 has none. The line is low before the frame, so the first preamble edge rises.
- End of frame (5.8.1): after the last bit of EOP the transmitter adds one more transition at the end of
  that bit cell (the trailing edge), so the receiver can clock in the last bit. If the trailing edge leaves
  the line high, drive it low again (the spec's figure shows about 1 UI later); the line then stays low
  until the next frame.

**Timing limits the judge checks.** (5.8.4 BMC common, 5.8.5 BMC transmitter normative requirements)
- tUnitInterval: every bit cell (start transition to the next start transition, the trailing edge ending
  the last cell) is 3.03 to 3.70 us; fBitRate of every frame 270 to 330 kbit/s (300 nominal).
- pBitRate: the bit rate over the rest of the packet differs from the rate over the 64 Preamble bits by at
  most 0.25 %.
- tInterFrameGap: at least 25 us from the end of the last bit (the trailing edge) of one frame to the
  first edge of the next.
- tEndDriveBMC: if the trailing edge leaves the line high, it is low again within 23 us of that edge.
- The line is low at the start and between frames, frames come in message order, nothing after the last.

**The other side.** None. No replies; the line is never driven by anyone else.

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
