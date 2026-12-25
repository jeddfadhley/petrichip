# Task: SLE 4442 memory-card reader on Chronium (Round 5)

**Protocol.** Siemens/Infineon SLE 4432/4442 "Intelligent 256-Byte EEPROM" synchronous
memory card (2-wire + reset, ISO/IEC 7816-10 type). Public spec: the SLE 4442 data sheet,
https://www.infineon.com (sections "Transmission Protocol": Reset and Answer-to-Reset, Command
Mode, Outgoing Data Mode, Processing Mode, Break; "Commands"; "AC Characteristics"), and
ISO/IEC 7816-10 (answer to reset of synchronous cards). No network: the facts below
are what the judge relies on.

**Your role.** The reader (interface device): you drive RST and CLK, and I/O while entering
commands. A simulated SLE 4442 card drives I/O when the spec says it does.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** RST on pin 8 = uo_out[0]; CLK on pin 9 = uo_out[1] (both push-pull, idle low).
I/O on pin 0 = uio[0]: open-drain, pulled up; pull it low or release it, never drive it high.

**Settings fixed for this test.** Card type SLE 4442. CLK at most 50 kHz (spec range 7-50 kHz).

**One message.** `send(bench, msg)` gets a dict `{"cmd": c, "addr": a, "data": d}`, each an
int 0-255: one command entry. `cmd` is one of 0x30 read main memory, 0x31 read security memory,
0x33 compare verification data, 0x34 read protection memory, 0x38 update main memory, 0x39
update security memory, 0x3C write protection memory ("Commands"). Send `addr` and `data`
exactly as given, also where the spec calls them don't-care. Example:
`{"cmd": 0x38, "addr": 0xFF, "data": 0x5A}`.
**Payload bits of one message:** 24 (control, address and data byte).

**What must be on the wire** ("Transmission Protocol").
- Once, before the first command: reset and answer to reset. With CLK low raise RST, give
  exactly one CLK pulse while RST is high, lower RST (CLK low), then give 32 CLK pulses: the card
  outputs its 32 ATR bits on I/O, each valid from a falling CLK edge to the next.
- Command entry: start condition (I/O falls while CLK is high; I/O high before), then 24 data
  bits, control byte, address byte, data byte, each byte LSB first. I/O changes only while CLK
  is low; the card samples on the rising CLK edge. Then stop condition: I/O low while CLK is low,
  CLK rises, I/O is released (rises) while CLK is high, CLK falls. RST stays low.
- After the stop condition, release I/O and let the card finish the command:
  - Read commands (outgoing data mode): the card puts the first bit out at the falling edge that
    ends the stop pulse, the next at each falling edge. Give 8 x n + 1 CLK pulses, n = 256 - addr
    bytes for 0x30, n = 4 for 0x31 and 0x34; the extra pulse returns I/O to high. You may instead
    end a read early with a break: raise RST while CLK is low, lower it again, no CLK pulse in
    between.
  - Write and compare commands (processing mode): the card pulls I/O low at the falling edge that
    ends the stop pulse. Keep giving CLK pulses until the card releases I/O (high). Never break
    (RST) during processing, and do not leave the last write unfinished.
- The next start condition comes only after this. Between commands CLK and RST rest low and I/O
  is released (high). No idle-time minimum.

**Timing limits the judge checks** ("AC Characteristics"), on every CLK pulse, including the one
in reset and the ones while the card outputs:
- CLK high >= 9 us; CLK low between two pulses >= 9 us; rising edge to rising edge >= 20 us
  (f_CLK <= 50 kHz).
- Setup: an I/O or RST change made while CLK is low is >= 1 us before the next CLK rise.
- Hold: it is >= 1 us after the previous CLK fall. RST never changes while CLK is high.
- Start/stop: the I/O edge inside CLK high is >= 1 us after CLK rises and >= 1 us before it falls.
- Order: reset + 32 ATR pulses before the first start condition; no RST during processing.
The 7 kHz minimum is not checked, but the trace is cut at 100,000,000 clocks.

**The other side.** An SLE 4442 card model. ATR: A2 13 10 91. It changes I/O 2 us after a falling
CLK edge (spec: at most 2.5 us). Processing lasts 255 CLK pulses for 0x38/0x39, 124 for 0x3C, 2
for 0x33: wait for I/O to go high, do not count. Its memory contents are not judged.

**Host.** Your handin.py defines `async def setup(bench)` (load and start firmware, set idle pin levels; it does not see the messages), `async def send(bench, msg)` (called once per message, in order) and optionally `async def finish(bench)` (return when the last message is on the wire). In send() the host may write at most ceil(payload bits / 8) + 4 words to the chip per message, and finish() at most 4; reads are free. Host words carry the message's fields as given (split into bytes or words as you like): no line coding, bit timing, checksums or other protocol work on the host, and no writes to pin registers or pin configuration after setup(). Pins move only by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model at this clock, records every pin on every clock, and checks the recording with an independent decoder of this protocol and the limits above. It then reruns the same hand-in on the chip's RTL. You get one hand-in; there is no second.
