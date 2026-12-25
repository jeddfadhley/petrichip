# Task: EM4305 reader-to-tag (downlink) transmitter on Chronium (Round 5)

**Protocol.** EM Microelectronic EM4205/EM4305 125 kHz RFID, reader-to-tag commands.
Spec: EM4305 datasheet, https://www.emmicroelectronic.com/product/lf-animal-ids/em4305
(reader-to-tag communication: First Field Stop, write bit coding, command format,
commands Login / Write Word / Protect, data block parity).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The reader: you switch the 125 kHz field on and off to send commands.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.
**Pins.** Antenna drive on pin 8 = uo_out[0] (output only).

**Settings fixed for this test.** Field 125 kHz: one RF period = 8 us = 400 clocks.
Field on = carrier on the pin: high 200 clocks, low 200 clocks, repeated; a burst of
carrier starts with a rising edge and ends after a complete low half. Field off = pin low.

**One message.** A dict, one of `{"cmd": "login", "password": p}`,
`{"cmd": "write", "addr": a, "data": d}`, `{"cmd": "protect", "data": d}`;
a in 0..15, p and d in 0..2^32-1. Example: `{"cmd": "write", "addr": 5, "data": 0x12345678}`.
**Payload bits of one message:** 3 (command) + 4 (address, write only) + 32 (word) = 35 or 39.

**What one message must put on the wire** (datasheet, command format). After at least
400 RF periods of field, a First Field Stop, then these bits in order:
- a 0; the command bits C0 C1 C2 and their even parity: login 0 0 1 1, write 0 1 0 1,
  protect 1 1 0 0;
- write only: address A0 A1 A2 A3 (least significant bit first), 0, 0, then the even
  parity of those six bits;
- the 32-bit word (the password for login) as four rows D0..D7, D8..D15, D16..D23,
  D24..D31, each least significant bit first and followed by its even parity bit;
  then 8 column parity bits P0..P7, Pj = Dj xor Dj+8 xor Dj+16 xor Dj+24;
- a stop bit 0. So login and protect are 50 bits, write is 57 bits.

Bit coding (datasheet, write bit coding): every bit lasts 32 RF periods. A 1 is 32
periods of field. A 0 is 16 carrier cycles of field followed by a field stop (write
gap) of 16 RF periods. After the stop bit's gap the field goes back on and stays on
for at least 400 RF periods (the tag executes and answers) before the next First
Field Stop; also after the last message (the field may keep running after finish();
the judge records 200,000 more clocks).

**Timing limits the judge checks** (a field-off time = the pin's low time before the
next rising edge minus 200 clocks, i.e. from the end of the last complete carrier cycle):
- carrier: each cycle 396..404 clocks (125 kHz +-1 %), each high half 180..220 clocks;
- First Field Stop: 55 +-1 RF periods off, 21,600..22,400 clocks (datasheet, First Field Stop);
- write gap of each 0: 16 +-1 RF periods off, 6,000..6,800 clocks (datasheet, write bit coding);
- between two field stops of a command exactly 16 + 32 x k carrier cycles (k 1-bits,
  then the field-on part of a 0): every bit is 32 RF periods;
- at least 400 RF periods (3.2 ms) of field before every First Field Stop and after
  the last bit of every command; no other field stops;
- the bits on the wire, check bits included, exactly as above.
The whole run must end within 30,000,000 clocks; one command takes about 0.75 M clocks
plus the field time between commands.
**The other side.** No replies are judged; the tag's answer is not on this pin.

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
