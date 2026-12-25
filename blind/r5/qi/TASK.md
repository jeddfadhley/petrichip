# Task: Qi packet transmitter (Power Receiver to Power Transmitter) on Chronium (Round 5)

**Protocol.** Qi wireless power, receiver-to-transmitter communication (load modulation).
Public spec: https://www.wirelesspowerconsortium.com/ (WPC "System Description, Wireless
Power Transfer, Volume I: Low Power, Part 1: Interface Definitions", v1.1/v1.2, section 6.3
"Communications Interface": 6.3.1 bit encoding, 6.3.2 byte encoding, 6.3.3 packet structure).
You have no network; the facts below are the ones the judge relies on.
**Your role.** The Power Receiver: you produce the demodulated data line the transmitter sees.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** Qi data line on pin 8 = uo_out[0] (driven only by the chip). Only its transitions
carry information; set it high in setup() and leave it there until the first packet.

**Settings fixed for this test.** f_CLK = 2 kHz, so one bit t_CLK = 500 us = 25,000 clocks
(6.3.1). Differential bi-phase, bytes LSB first with odd parity (6.3.2).

**One message.** `send(bench, msg)` receives a list of ints 0..255: `[header, m1, ..., mN]`,
the header byte followed by exactly N message bytes, N given by the header (6.3.3):
0x00-0x1F: N = 1; 0x20-0x7F: N = 2 + (header - 0x20) // 16; 0x80-0xDF: N = 8 + (header - 0x80) // 8;
0xE0-0xFF: N = 20 + (header - 0xE0) // 4 (so 1..27). Any header may appear (standard packet
types, proprietary, reserved). The checksum is NOT in the message. Example: `[0x03, 0xF6]`.
**Payload bits of one message:** 8 x len(msg) (header and message bytes).

**What one message must put on the wire.** Exactly one packet per message, in order (6.3.3):
1. Preamble: 11 to 25 ONE bits.
2. The header byte, the N message bytes, then the checksum byte = XOR of the header and all
   message bytes. Your firmware computes it.
3. Every byte is 11 bits (6.3.2): a start bit (ZERO), the 8 data bits least significant bit
   first, a parity bit (odd parity: the 8 data bits and the parity bit hold an odd number of
   ONEs), a stop bit (ONE).
4. Bit encoding (6.3.1): every bit lasts one t_CLK and begins with a transition of the line.
   A ONE has a second transition in its middle (half a t_CLK after its start); a ZERO has none.
5. Fixed for this test: the last bit of a packet (the checksum's stop bit) is closed by one
   more transition at its end, one t_CLK after it began. Then the line stays without
   transitions until the next packet's first preamble transition.

**Timing limits the judge checks.**
- Bit duration (start transition to next bit's start transition, or to the closing
  transition): f_CLK = 2 kHz +- 4 % (6.3.1), i.e. 480.8..520.8 us = 24,039..26,041 clocks.
- Each half of a ONE bit: half of that, 12,020..13,020 clocks (6.3.1: the middle transition
  falls on the clock's falling edge; this test takes the clock as 50 % duty).
- Preamble length 11..25 ONE bits (6.3.3).
- Quiet before every packet (test framing, not a spec number): at least 1 ms (50,000 clocks)
  with no transition before its first preamble transition, counted from the previous closing
  transition, or from the start of the recording (or a lone setup edge) for the first packet.
- The judge also reads every packet itself: framing, parity, length, checksum, bytes = message.
- The whole run (setup, all messages, finish) plus 100,000 clocks recorded after finish() returns
  must fit in 94,000,000 clocks; return only once the closing transition of the
  last packet is out.

**The other side.** None. The transmitter does not reply (its FSK channel is not used here).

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
