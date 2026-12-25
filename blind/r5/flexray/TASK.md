# Task: FlexRay frame transmitter on Chronium (Round 5)

**Protocol.** FlexRay. Public spec: FlexRay Communications System Protocol Specification v3.0.1
(FlexRay Consortium 2010, https://www.flexray.com; same text as ISO 17458-2): ch. 3 (coding), ch. 4
(frame format, CRCs 4.5), App. A (constants), App. B (parameters). You have no network.

**Your role.** The communication controller of one node, sending frames on channel A (its TxD bit stream).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** The bit stream (logic level of TxD/RxD: HIGH = idle / 1, LOW = 0) on pin 8 = uo_out[0].
It must be HIGH from the end of setup() on, except while a frame is sent.

**Settings fixed for this test.** Channel A; 10 Mbit/s (gdBit = 100 ns = 5 clocks); no minislot grid
is modelled, but gdMinislot = 6 µs bounds the DTS (below). The node owns every slot in the messages.

**One message** (one frame) is a dict: `id` 1..2047 (frame ID), `cycle` 0..63 (cycle count), `ppi`
(payload preamble indicator), `nfi` (null frame indicator as on the wire: 0 = null frame), `sync`,
`startup` (each 0/1), `dynamic` (0 = static segment frame, 1 = dynamic segment frame), `data` (list
of 0..254 bytes, always an even count). Static frames have id 1..1023 and all have the same data
length within one test; dynamic frames have id 1024..2047, sync = startup = 0, nfi = 1. A null frame
has all-zero data. Example: `{"id": 1500, "cycle": 63, "ppi": 0, "nfi": 1, "sync": 0, "startup": 0,
"dynamic": 1, "data": [0, 255, 18, 52]}`. Messages come in schedule order; send them in that order.
**Payload bits of one message:** 8 x len(data) + 22 (11 id + 6 cycle + 4 indicators + 1 dynamic).

**What one message must put on the wire** (all bits MSB first):
- Frame (ch. 4): header = reserved bit (0), ppi, nfi, sync, startup, frame ID (11 bits), payload
  length (7 bits, = len(data)/2, 4.2.6), header CRC (11 bits), cycle count (6 bits); then the data
  bytes; then the 24-bit frame CRC.
- Header CRC (4.5.1): polynomial x^11+x^9+x^8+x^7+x^2+1, init 0x01A, over sync, startup, frame ID
  and payload length (20 bits). Frame CRC (4.5.2): polynomial 0x5D6DCB (x^24 term omitted), init
  0xFEDCBA (channel A), over the whole header and the payload. Both: no final inversion.
- Coding (3.2.1.1): TSS = gdTSSTransmitter bits LOW, any value 3..15; FSS = 1 bit HIGH; every byte
  of the frame (header, data, CRC) preceded by a BSS (1 bit HIGH, 1 bit LOW); after the last CRC
  byte the FES (1 bit LOW, 1 bit HIGH).
- Static frame: after the FES the line stays HIGH. Dynamic frame: right after the FES the DTS:
  LOW for 1..60 bits (at least one bit; less than one minislot), then HIGH (1 bit, then idle).
- Then the channel idle delimiter (3.2.1.2, cChannelIdleDelimiter = 11): at least 11 more HIGH bit
  times before the next TSS; also at least 11 HIGH bit times before the first frame.

**Timing limits the judge checks.**
- Bit time: gdBit = 100 ns +- 0.15 % (cClockDeviationMax = 0.0015, App. A). Measured as: every
  edge of a frame, n bits after its TSS falling edge, at n x 5 clocks +- (0.0015 x n x 5 + 0.5)
  clocks. In practice every bit is exactly 5 clocks; no stalls inside a frame.
- TSS 3..15 bits; DTS LOW part 1..60 bits; >= 11 HIGH bits (after the FES or DTS HIGH bit, and
  before the first TSS) between frames; the HIGH idle after the last frame lasts to the end.
- Every bit level, including FSS, BSS, FES and DTS, must be as above.

**The other side.** None: no replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start firmware, set idle pin
levels; it does not see the messages), `async def send(bench, msg)` (called once per message, in
order) and optionally `async def finish(bench)` (return when the last message is on the wire). In
send() the host may write at most ceil(payload bits / 8) + 4 words to the chip per message, and
finish() at most 4; reads are free. Host words carry the message's fields as given (split into bytes
or words as you like): no line coding, bit timing, checksums or other protocol work on the host, and
no writes to pin registers or pin configuration after setup(). Pins move only by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model at this
clock, records every pin on every clock, and checks the recording with an independent decoder of
this protocol and the limits above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
