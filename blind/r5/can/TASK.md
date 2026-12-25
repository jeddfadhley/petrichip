# Task: CAN (Classical CAN) transmitter on Chronium (Round 5)

**Protocol.** Controller Area Network, Classical CAN frames (CAN 2.0A base and 2.0B extended format).
Public spec: Bosch "CAN Specification Version 2.0" (1991), e.g. http://esd.cs.ucr.edu/webres/can20.pdf,
Part B sections 3.2.1, 3.2.2, 3.2.5, 6, 9, 10 (same frames as ISO 11898-1:2015, Classical CAN). No CAN FD.
You have no network; the facts below are the ones the judge relies on.

**Your role.** The transmitting node: it sends every message as one frame.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** The CAN bus is ONE wire on uio pin 0, wired-AND, pulled up (the other node also drives it).
Dominant (0) = pull the pin low; recessive (1) = release it (not driven). Never drive it high. It is
recessive from reset.

**Settings fixed for this test.** 500 kbit/s: one bit = 2.000 us = 100 clocks.

**One message.** A dict `{"ext": 0|1, "id": int, "rtr": 0|1, "data": [int, ...]}`. ext=0: base format,
11-bit id 0..0x7EF; ext=1: extended format, 29-bit id 0..0x1FBFFFFF (ID-28..ID-22 never all 1, 3.2.1).
rtr=0: data frame, data has 0..8 bytes (0..255), DLC = len(data). rtr=1: remote frame, data is [], DLC = 0.
Example: `{"ext": 1, "id": 0x1ABCDE5, "rtr": 0, "data": [0x00, 0xFF, 0x5A]}`.
**Payload bits of one message:** 11 or 29 (id) + 1 (ext) + 1 (rtr) + 4 (DLC) + 8 x len(data).

**What one message must put on the wire** (3.2.1 Data frame, 3.2.2 Remote frame). All fields MSB first.
Base: SOF (0), ID-10..ID-0, RTR, IDE=0, r0=0, DLC (4 bits), data bytes, CRC. Extended: SOF (0),
ID-28..ID-18 (id >> 18), SRR=1, IDE=1, ID-17..ID-0, RTR, r1=0, r0=0, DLC (4 bits), data bytes, CRC.
RTR = 0 in a data frame, 1 in a remote frame (no data field).
CRC sequence: 15 bits, CRC-15 with generator x^15+x^14+x^10+x^8+x^7+x^4+x^3+1 (0x4599), register
starting at 0, over the unstuffed bits from SOF to the last data bit (3.2.1 CRC field).
Bit stuffing (6): from SOF to the last CRC bit, after 5 equal consecutive bits insert one bit of the
opposite value; stuff bits count in the next run of 5. This includes a stuff bit right after the CRC
sequence if its last 5 bits are equal.
Then, unstuffed: CRC delimiter 1, ACK slot (send 1: release the line, the other node pulls it low), ACK
delimiter 1, End of Frame = 7 bits of 1 (3.2.1).
Between frames (3.2.5): at least 3 recessive bits of intermission after EOF; the bus may then stay idle
any time. Send the messages in the order given, each exactly once; nothing else on the bus (no error or
overload frames).

**Timing limits the judge checks.**
- Bit time (9, 10): every edge must be within 1.58 % of the elapsed time (plus 20 ns) of its nominal
  place, counted in 100-clock bits from your last recessive-to-dominant edge (SOF, or later ones in the
  frame), where receivers resynchronise. In practice: keep every bit 99..101 clocks and do not drift.
- Before the first SOF the bus must have been recessive for 11 bit times (a node starts only after 11
  recessive bits; ISO 11898-1 bus integration).
- Next SOF no earlier than 3 bit times after the last EOF bit (3.2.5), with the same 1.58 % tolerance.
- No edge on the bus after the last frame. Your firmware must keep up: a slower host only makes the gaps
  longer, which is allowed.

**The other side.** One receiving CAN node. It hard-synchronises on SOF, resynchronises on every
recessive-to-dominant edge, samples at 75 % of the bit, removes stuff bits, and if the frame's CRC
matches it drives the ACK slot dominant for exactly one bit time (3.2.1 ACK field). A frame it does not
acknowledge fails. It never sends anything else. You need not read the ACK.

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
