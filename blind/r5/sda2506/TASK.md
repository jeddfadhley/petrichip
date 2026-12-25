# Task: SDA 2506-5 EEPROM write/erase controller on Chronium (Round 5)

**Protocol.** Siemens SDA 2506-5, serial nonvolatile 1-Kbit (128 x 8) EEPROM, three-line
bus (CLK, DATA, CE). Spec: the Siemens SDA 2506-5 data sheet ("Nonvolatile Memory
1-Kbit E2PROM", Siemens Semiconductor Group; no stable official URL, mirrored on data
sheet archives as "SDA2506"): sections Pin description, Functional description
(shifting in, erase, write) and AC characteristics. You have no network; the facts
below are the ones the judge relies on.

**Your role.** The bus controller (the microcontroller side): you shift erase and write
commands into the EEPROM and time its programming pulse. Reads are not part of this test.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CLK on 8 = uo_out[0]; DATA on 9 = uo_out[1]; CE on 10 = uo_out[2]. All
three are driven only by the chip (push-pull outputs). Idle: CE high, CLK low.

**Settings fixed for this test.** Address 7 bits (0..127), data 8 bits. Your choice of
clock rate within the limits below (the device's maximum is about 125 kHz).

**One message.** A dict, either `{"op": "write", "addr": A, "data": D}` (A 0..127,
D 0..255) or `{"op": "erase", "addr": A}`. Example: `{"op": "write", "addr": 5, "data": 200}`.
12 to 16 messages, writes and erases mixed, in order.
**Payload bits of one message:** 7 (address) + 1 (erase or write) + 8 for a write's data:
16 for a write, 8 for an erase.

**What one message must put on the wire** (Functional description).
1. Shifting in, with CE high: the EEPROM samples DATA on each CLK rising edge. Every
   field is sent least significant bit first. Write: 16 bits = data D0..D7, then
   address A0..A6, then the control bit = 1. Erase: 8 bits = address A0..A6, then the
   control bit = 1 (the data byte is not used; the control bit 0 means read).
2. CLK low, set DATA to the mode select: low = write, high = erase.
3. Pull CE low: this starts programming the addressed byte (erase or write). Hold CE
   low for the programming time with CLK low and DATA unchanged, then raise CE.
   CE high ends the operation and the bus is ready for the next command.
Messages go out one after another, each a complete command with its own CE pulse.
Before the first command CE must go high (lines are low at power-up; that is fine).

**Timing limits the judge checks** (AC characteristics; 1 us = 50 clocks):
- CLK high time >= 4 us; CLK low time >= 4 us (between rising edges of a command).
- DATA setup >= 1 us before every CLK rising edge; DATA hold >= 1 us after it.
- Last CLK falling edge to CE falling edge >= 4 us; CE must not fall with CLK high.
- DATA (mode select) setup >= 1 us before CE falls, and DATA stays unchanged while CE
  is low.
- Programming time: CE low >= 10 ms for every erase and write. No CLK edges while CE
  is low.
- CE rising edge to the next CLK rising edge >= 4 us.
- The trace must not end with CE low. The whole run (all messages) must fit in
  20,000,000 clocks (400 ms).

**The other side.** The EEPROM sends nothing back during erase or write; there are no
replies or acknowledges to wait for.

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
