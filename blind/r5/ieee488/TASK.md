# Task: IEEE-488 (GPIB) controller-talker on Chronium (Round 5)

**Protocol.** IEEE 488.1 General Purpose Interface Bus, parallel (GPIB/HP-IB).
Public spec: https://standards.ieee.org/standard/488_1-1987.html (IEEE Std 488.1-1987,
reaffirmed 2003; = IEC 60625-1): clause 2.3 Source Handshake (SH) and its time value T1,
2.4 Acceptor Handshake (AH), 2.5/2.6 Talker (END), 2.9 Parallel Poll (IDY), 2.12
Controller (ATN), clause 3 electrical (logic levels), the multiline message coding table.
You have no network; the facts below are the ones the judge relies on.

**Your role.** Controller-in-charge and talker, the only source on the bus:
interface messages (ATN true) and data bytes (ATN false).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** All lines are negative logic: low = true, high = false (clause 3).
uio pins (pulled up, so they read false when released): 0 = NRFD, 1 = NDAC (driven only
by the listeners: never drive these), 2 = DAV, 3 = EOI, 4 = ATN, 5 = DIO1, 6 = DIO2,
7 = DIO3. Outputs: 8 = uo_out[0] DIO4, 9 = DIO5, 10 = DIO6, 11 = DIO7, 12 = DIO8.
So DIO1-DIO8 are pins 5-12 in order. DAV, EOI and ATN must be false (high) from the
start of the recording and whenever you are not using them.

**Settings fixed for this test.** Parallel 8-bit three-wire handshake; T1 for the
standard (open-collector) bus, >= 2 us; DIO8 false with ATN true.

**One message.** A dict `{"cmd": [...], "data": [...], "end": bool}`.
`cmd`: 0-8 ints 0x00-0x7F, interface message bytes (LAG 0x20-0x3F incl. UNL 0x3F,
TAG 0x40-0x5F incl. UNT 0x5F, secondaries 0x60-0x7F, commands GTL SDC PPC GET TCT LLO
DCL PPU SPE SPD). `data`: 0-96 ints 0-255. `end`: the last data byte carries END;
always False when `data` is empty. At least one byte per message.
Example: `{"cmd": [63, 69, 39, 127], "data": [72, 105, 10], "end": True}`.
**Payload bits of one message:** 8 x (len(cmd) + len(data)) + 1.

**What one message must put on the wire.** Every `cmd` byte, in order, with ATN true;
then every `data` byte, in order, with ATN false (empty `cmd`: ATN stays false, the data
continue the previous talk). Byte bit 0 on DIO1 ... bit 7 on DIO8; a 1 bit is a low
(true) DIO line. Each byte is one three-wire handshake (clause 2.3): put the byte (and
ATN, EOI) on the lines; wait until NRFD is false (high) and T1 has passed; set DAV true
(low); wait until NDAC is false (high); set DAV false. Only then change the lines for
the next byte. With `end` True, EOI is true during the last data byte's handshake (END,
clauses 2.5/2.6) and false for every other byte. Never have EOI and ATN true at the same
time (IDY, parallel poll, clause 2.9). Between messages the bus idles with ATN false;
no other bytes on the bus.

**Timing limits the judge checks.** (clause 2.3, SH)
- T1: DIO1-8, ATN and EOI unchanged for >= 2 us (100 clocks) before DAV goes true.
- DIO1-8, ATN and EOI unchanged while DAV is true and on the clock DAV goes false;
  change them only after DAV is false.
- DAV goes true only while NRFD is false (all listeners ready).
- DAV goes false only after NDAC is false (all listeners accepted).

**The other side.** The listeners' combined acceptor handshake (clause 2.4) on NRFD/NDAC
(open drain, pulled up); it takes part in every byte, ATN true or false. Ready: NRFD
false, NDAC true. On DAV true it sets NRFD true within ~100 ns, then NDAC false after
0.5-8 us. On DAV false it sets NDAC true within ~100 ns, then NRFD false after 0.3-50 us.
Follow the lines; do not assume fixed delays.

**Host.** Your handin.py defines `async def setup(bench)` (load and start firmware, set
idle pin levels; it does not see the messages), `async def send(bench, msg)` (called
once per message, in order) and optionally `async def finish(bench)` (return when the
last message is on the wire). In send() the host may write at most ceil(payload bits /
8) + 4 words to the chip per message, and finish() at most 4; reads are free. Host words
carry the message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no writes to pin
registers or pin configuration after setup(). Pins move only by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the reference
model at this clock, records every pin on every clock, and checks the recording with an
independent decoder of this protocol and the limits above. It then reruns the same
hand-in on the chip's RTL. You get one hand-in; there is no second.
