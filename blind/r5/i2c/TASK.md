# Task: I2C controller (write transfers) on Chronium (Round 5)

**Protocol.** I2C-bus (Inter-IC bus). Public spec: NXP UM10204 "I2C-bus specification
and user manual", Rev. 7.0, 1 Oct 2021, https://www.nxp.com/docs/en/user-guide/UM10204.pdf
(sections 3.1.1-3.1.6, 3.1.10, 3.1.12, 6.1 Table 10 and Figure 38). You have no
network; the facts below are the ones the judge relies on.

**Your role.** The controller (master), writing to a target (slave). Single controller.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** SCL on pin 0 = uio[0]; SDA on pin 1 = uio[1]. Both are open drain with
pull-ups (3.1.1): pull a line low by driving 0, release it (output disabled) for high.
Never drive a line high. Both lines must be released (high) before and after transfers.

**Settings fixed for this test.** Standard-mode (SCL <= 100 kHz), 7-bit addressing, writes only.

**One message.** A dict `{"addr": a, "data": [b0, b1, ...]}`: `a` is the target's 7-bit
address, 0x08..0x77 (3.1.12, Table 3: no reserved addresses); `data` is a list of 0 to 64
bytes (ints 0..255), possibly empty (an address-only transfer). Example:
`{"addr": 0x50, "data": [0x00, 0xFF, 0x80]}`. Up to 14 messages, in order.
**Payload bits of one message:** 7 (address) + 8 x len(data).

**What one message must put on the wire.** Exactly one transfer (3.1.4-3.1.6, 3.1.10):
START (SDA falls while SCL is high); the address byte = 7-bit address then R/W = 0
(the address shifted left one place, LSB 0); then each data byte in list order; STOP (SDA rises while SCL is high).
Each byte is 8 bits, MSB first, followed by a 9th clock in which the controller releases
SDA and the target pulls it low (ACK). SDA may change only while SCL is low, except for
START and STOP. Every message ends with STOP; do not join messages with a repeated
START. No SCL pulses outside START..STOP. Idle time between messages is free (subject to
tBUF below).

**Timing limits the judge checks** (Table 10, Standard-mode column; measured on the wire
in 20 ns steps, from the first clock at which a line shows its new level):
- SCL clock period >= 10 us (fSCL <= 100 kHz), rising-to-rising and falling-to-falling
  edge, within a transfer.
- tLOW (SCL low) >= 4.7 us; tHIGH (SCL high, between bits) >= 4.0 us.
- tHD;STA >= 4.0 us: from START (SDA falling) to the first SCL falling edge.
- tSU;DAT >= 250 ns: SDA's last change before an SCL rising edge that clocks a bit.
- tVD;DAT <= 3.45 us: every SDA change in an SCL low period that precedes a bit
  (address, data or ACK) comes at most 3.45 us after SCL fell.
- tHD;DAT >= 0: SDA may change on the same clock as SCL falls, never on a clock where
  SCL rises, nor while SCL is high (that would be a START or STOP).
- tSU;STO >= 4.0 us: from the last SCL rising edge to STOP (SDA rising).
- tBUF >= 4.7 us: from a STOP to the next START.
The whole run, setup included, must end within 4,000,000 clocks (80 ms); after your
finish() returns, the judge records 20,000 more clocks, which must be idle. There is no
lower limit on SCL frequency, but aim close to 100 kHz.

**The other side.** One target model on the bus answers at every address. After the
falling SCL edge that ends the 8th bit of each byte (address with R/W = 0, and every data
byte) it pulls SDA low 300 ns later and releases it 300 ns after the falling SCL edge
that ends the 9th (ACK) clock. It never stretches SCL. You need not handle NACK.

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
