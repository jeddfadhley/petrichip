# Task: HDMI-CEC initiator on Chronium (Round 5)

**Protocol.** HDMI Consumer Electronics Control (CEC). Public spec: https://www.hdmi.org/spec/index
(HDMI Specification 1.4b, Supplement 1 "CEC", sections CEC 5.2.1, 5.2.2, 6, 6.1, 9.1).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The initiator: you send every frame; followers only acknowledge.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CEC line on uio pin 0. It is open drain (CEC 4): pulled up, the followers also
drive it low. Pull it low or release it; never drive it high. Leave it released when idle.

**Settings fixed for this test.** Standard CEC bit timing (the only one), one CEC bus,
every logical address 0-14 present (see "The other side").

**One message.** A dict `{"src": s, "dst": d, "data": [b0, b1, ...]}`: s = initiator
logical address 0-15 (15 = unregistered), d = destination 0-15 (15 = broadcast), s != d;
data = 0-15 bytes 0-255 (opcode, then operands). Empty data = a polling message (header
block only). Example: `{"src": 4, "dst": 15, "data": [0x82, 0x10, 0x00]}`.
**Payload bits of one message:** 8 (two 4-bit addresses) + 8 x len(data).

**What one message must put on the wire** (CEC 6, 6.1). One frame per message, in order,
each sent once: a start bit, then the header block, then one data block per byte of data.
Header block byte = src in the high nibble, dst in the low nibble. Each block = 8
information bits, most significant bit first, then the EOM bit (1 on the last block of the
frame, 0 on every other block), then the ACK bit, which the initiator always sends as a
logical 1. A frame has at most 16 blocks.

**Timing limits the judge checks.** Times from a falling edge of the line (ms).
- Start bit (CEC 5.2.1): low 3.7 +-0.2 (3.5 to 3.9); period, its falling edge to the
  first data bit's falling edge, 4.5 +-0.2 (4.3 to 4.7).
- Data bit (CEC 5.2.2): logical 0 = low 1.5 +-0.2 (1.3 to 1.7); logical 1 = low
  0.6 +-0.2 (0.4 to 0.8); bit period, falling edge to next falling edge, nominal 2.4, at
  least 2.05 and at most 2.75. This holds for every bit followed by another bit of the same
  frame, including an ACK bit that a follower held low (count from the ACK bit's falling
  edge, not from the line's release).
- Signal free time (CEC 9.1): before the start bit of every frame after the first, the line
  must have been free for at least 7 nominal bit periods (16.8 ms), counted from the end
  of the previous frame's last bit period (its ACK bit's falling edge + 2.4 ms). So the
  ACK bit's falling edge to the next start bit's falling edge must be at least 19.2 ms.
  Before the first frame: at least 5 bit periods (12 ms) of free line, counted from the
  start of the recording (clock 0, before setup()).
- The last block of every frame has EOM = 1 (CEC 6.1); a frame may not stop early.

**The other side.** A follower model sits on the CEC line at every logical address 0-14.
For a directly addressed frame (dst 0-14) it acknowledges every block, header included
(CEC 6.1): on the falling edge of your ACK bit it pulls the line low until 1.5 ms after
that edge (a logical 0 = ACK), then releases it. For a broadcast frame (dst 15) nobody
pulls the ACK bit: your logical 1 stays a 1, which for broadcast means accepted. Every
block is acknowledged, so no retransmission is ever needed; do not retransmit.
The whole run is capped at 195,950,000 clocks (about twice the slowest legal timing).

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
