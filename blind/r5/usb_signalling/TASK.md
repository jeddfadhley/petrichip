# Task: USB low-speed signalling transmitter on Chronium (Round 5)

**Protocol.** Universal Serial Bus, low-speed (1.5 Mb/s) signalling. Public spec:
https://www.usb.org/document-library/usb-20-specification (Universal Serial Bus
Specification Revision 2.0: 7.1.7-7.1.11, 7.1.13, 7.1.18, Tables 7-2, 7-10; 8.1-8.4,
Table 8-1). You have no network; the facts below are the ones the judge relies on.
**Your role.** A low-speed USB function (device) sending packets upstream to the host.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** D+ on pin 8 = uo_out[0]; D- on pin 9 = uo_out[1]. Only the chip drives them
(push-pull; there is no host and no pull-up resistor in this test).
**Settings fixed for this test.** Low-speed, 1.5 Mb/s, low-speed polarity (7.1.7.1,
Table 7-2): J = D+ low, D- high (idle); K = D+ high, D- low; SE0 = both low.

**One message.** One packet, a dict `{"pid": int, "data": list of int}`. `pid` is the
4-bit PID code (Table 8-1): DATA0 = 0x3, DATA1 = 0xB, ACK = 0x2, NAK = 0xA,
STALL = 0xE. `data`: 0..8 bytes (0..255) for DATA0/DATA1 (8 = low-speed max packet
size; zero-length packets occur), always `[]` for ACK/NAK/STALL.
Example: `{"pid": 0xB, "data": [0x12, 0xFF, 0x00]}`.
**Payload bits of one message:** 4 (the PID code) + 8 x number of data bytes.
**What one message must put on the wire.** In order, every field least significant
bit first (8.1):
- SYNC 00000001 (8.2; on the wire KJKJKJKK).
- PID byte: the 4-bit code in bits 0-3, its ones' complement in bits 4-7 (8.3.1).
- DATA0/DATA1 only: the data bytes, then CRC16 (8.3.5.2): x^16+x^15+x^2+1, register
  preset to all ones, data bits fed in wire order, the ones' complement of the
  remainder sent highest-order bit first. As a 16-bit value sent LSB first (low byte
  first) this is CRC-16/USB: 0xB4C8 for ASCII "123456789"; 0x0000 for no data.
  Handshakes have no data and no CRC (8.4.4).
- NRZI (7.1.8): a 0 changes the state J<->K, a 1 keeps it; the line is J before
  SYNC, so the first SYNC bit is the J->K start of packet (7.1.7.4.1).
- Bit stuffing (7.1.9): after six consecutive 1s (counting from the SYNC's last 1)
  insert a 0, also when the sixth 1 is the last bit before the EOP (7.1.9.1).
  Stuffed bits take one bit time like any other.
- EOP (7.1.7.4.2): SE0 for about two bit times, then J. Between packets and after the
  last one drive J. Never SE1; no SE0 except an EOP (reset/keep-alive are the host's).

**Timing limits the judge checks.** Per packet, against its own bit period (least-
squares fit to its J/K transitions), at one sample per clock:
- Data rate 1.5 Mb/s +-1.5%: 1.4775 .. 1.5225 Mb/s (7.1.11, Table 7-10 TLDRATE).
- Source jitter, upstream (7.1.13.1, Table 7-10): consecutive transitions within +-95 ns
  of a whole number of periods apart (TUDJ1); paired (one to the next-but-one) +-150 ns (TUDJ2).
- EOP SE0 lasts 1.25 .. 1.50 us (7.1.13.2, Table 7-10 TLEOPT), then J.
- EOP SE0 starts -40 .. +100 ns from the end of the last bit cell, i.e. SOP + (bits
  incl. stuff bits) x period (7.1.13.2, TLDEOP); the bit count must be exact.
- At least 2 bit times of J from the end of each EOP (SE0->J) to the next SOP, and
  before the first SOP (7.1.18.1); one clock of slack. At least 1 bit time of J
  after the last EOP.
- Before the firmware first drives J the pins may sit at their reset level (both low
  or both high).
**The other side.** None: the host and its replies are not modelled.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host (here the PID
check nibble, CRC, SYNC, NRZI, stuffing and EOP are firmware's), and no writes to
pin registers or pin configuration after setup(). Pins move only by firmware.
The whole run, setup included, must end within 2,000,000 clocks.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
