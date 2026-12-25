# Task: T55xx (T5557 / ATA5577) reader-to-tag downlink on Chronium (Round 5)

**Protocol.** Atmel/Microchip T5557 and ATA5577C 125 kHz read/write RFID tag, downlink
(reader to tag) "write data" protocol: on/off keying of the RF field with gaps. Spec: Atmel T5557
datasheet (doc 4517) and ATA5577C datasheet (doc 9187), www.microchip.com; sections "Downlink
Protocol / Write Data Decoding", "Write Mode Exit", "Programming", "Electrical Characteristics"
([DS] below).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The reader: you drive the RF field that the tag sees.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** The reader's carrier (the field) on pin 8 = uo_out[0], driven only by the chip.

**Settings fixed for this test.** Field frequency 125 kHz: field on = a square wave of period
8 us (400 clocks: 200 high, 200 low; the judge accepts periods of 100..150 kHz, the spec's
operating range). Field off (a gap) = the pin held low, no edges. FC = one field clock = 8 us.
All times below are measured edge to edge on the pin: a **gap** is the time from the last carrier
edge before it to the first carrier edge after it (any edge-free time longer than 2 FC is a gap);
a **field-on time** is from the first edge after a gap to the last edge before the next gap.

**One message.** A dict, one tag command ([DS] Downlink Protocol):
- `{"cmd": "write", "page": p, "lock": L, "data": D, "block": A}` standard write, or with
  `"password": P` added: protected (password) write;
- `{"cmd": "read", "page": p, "block": A}` direct access, optionally with `"password": P`;
- `{"cmd": "wake", "password": P}` AOR wake-up;  `{"cmd": "reset"}` reset.

p 0..1, L 0..1, D and P 0..0xFFFFFFFF (any 32-bit value, all-0 and all-1 included), A 0..7.
Example: `{"cmd": "write", "page": 0, "password": 305419896, "lock": 0, "data": 4294967295, "block": 7}`.
**Payload bits of one message:** the number of command bits below (2, 6, 34, 38 or 70).

**What one message must put on the wire.** Command bits, in this order, each field MSB first:
- write: `1`, p, [P: 32 bits, only if given], L, D: 32 bits, A: 3 bits (38 or 70 bits);
- read: `1`, p, [P: 32 bits, only if given], `0`, A: 3 bits (6 or 38 bits);
- wake: `1`, `0`, P: 32 bits (34 bits);  reset: `0`, `0` (2 bits).

Framing (pulse interval coding): field on, then a start gap, then for every bit a field-on time
(`0`: more than 16 and less than 31 FC, typically 24; `1`: more than 48 and less than 63 FC,
typically 56) followed by a write gap. After the last bit's gap the field stays on: more than
64 FC without a gap ends the command (write mode exit). Every command is its own sequence; the
field is never switched off except for gaps. Keep the field on after the last message.

**Timing limits the judge checks** (all [DS] Electrical Characteristics / Write Data Decoding):
- start gap: 10..50 FC; write gap (after every bit): 8..30 FC;
- each bit's field-on time inside the windows above (anything else is not a bit);
- carrier period 6.67..10 us (100..150 kHz) whenever the field is on;
- field on continuously before each start gap, counted from the end of the previous command's
  last gap: after a write at least 764 FC (64 FC write mode exit + 5.6 ms = 700 FC EEPROM
  programming, [DS] Programming); after a reset at least 256 FC (exit + 192 FC initialisation);
  after a read or wake at least 64 FC (exit). Before the first command: field on at least
  192 FC (power-up initialisation). After the last command: the same rule as before a next one.
- exactly one command per message, with exactly its bits.

**The other side.** A tag; its replies (load modulation) do not appear on this pin. None modelled.

**Host.** Your handin.py defines `async def setup(bench)` (load and start firmware, set idle pin
levels; it does not see the messages), `async def send(bench, msg)` (called once per message, in
order) and optionally `async def finish(bench)` (return when the last message is on the wire). In
send() the host may write at most ceil(payload bits / 8) + 4 words to the chip per message, and
finish() at most 4; reads are free. Host words carry the message's fields as given (split into bytes
or words as you like): no line coding, bit timing, checksums or other protocol work on the host, and
no writes to pin registers or pin configuration after setup(). Pins move only by firmware. After
finish() returns the judge records 10 ms more (500,000 clocks); the whole run may take at most
40,000,000 clocks.

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model at this
clock, records every pin on every clock, and checks the recording with an independent decoder of
this protocol and the limits above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.