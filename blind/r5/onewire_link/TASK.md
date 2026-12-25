# Task: 1-Wire bus master (link layer, writes) on Chronium (Round 5)

**Protocol.** Maxim/Analog Devices 1-Wire, standard speed. Public spec: Application
Note 126 "1-Wire Communication Through Software"
(https://www.analog.com/en/resources/technical-articles/1wire-communication-through-software.html,
Table 2, Figure 1); DS18B20 data sheet ("1-Wire Signaling": Initialization Procedure,
Read/Write Time Slots; AC Electrical Characteristics); Book of iButton Standards
(AN937), ch. 4. You have no network; the facts below are the ones the judge relies on.

**Your role.** The bus master, writing only (no read slots).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** The 1-Wire data line is **uio pin 0**: open drain, pulled up externally.
The master only ever pulls it low or releases it (never drives it high), so
the slave's presence pulse can reach the line (DS18B20, "Hardware Configuration").

**Settings fixed for this test.** Standard speed (not overdrive), one slave on the bus.

**One message.** One transaction: a Python `list` of 1 to 36 ints, each 0..255, the
bytes the master writes after the reset. The first byte is always a ROM command,
0xCC (Skip ROM), 0x55 (Match ROM, then the 8 ROM bytes as given) or 0xA5 (Resume),
never an overdrive command; the remaining bytes are any values. Example:
`[0x55, 0x28, 0x1A, 0x00, 0xFF, 0x7E, 0x03, 0x00, 0x2F, 0x4E, 0x00, 0xFF, 0x7F]`.
12 messages per run, at most 240 bytes in total.
**Payload bits of one message:** 8 x number of bytes.

**What one message must put on the wire.** (DS18B20 "Transaction Sequence",
"Initialization Procedure", "Write Time Slots"; AN126 Figure 1)
1. A reset pulse: the master pulls the line low, then releases it.
2. The slave answers with a presence pulse (see below). The master stays released.
3. Every byte of the message in order, each **least significant bit first**,
   one write time slot per bit: a write-1 slot is a short low then release; a
   write-0 slot holds the line low for most of the slot.
Every message starts with its own reset, and between resets come exactly the
slots of that message's bytes. The line idles high (released) between
messages, for as long as you like. Nothing else goes on the line.

**Timing limits the judge checks.** (DS18B20 AC table; AN937 ch. 4)
- Reset low tRSTL: 480 us <= t <= 960 us (upper bound from AN937).
- After the reset is released, the first slot's falling edge must come at least
  tRSTH 480 us + tREC 1 us = 481 us after the release (tRSTH, tREC).
- Write-1 low tLOW1: 1 us <= t < 15 us.
- Write-0 low tLOW0: 60 us <= t < 120 us.
- Slot length tSLOT >= 60 us plus recovery tREC >= 1 us: falling edge to the next
  slot's falling edge >= 61 us, and >= 1 us released between any two lows.
- Line high (released) at the start and end of the run; presence visible after every reset.

**The other side.** One slave device on uio pin 0. After the line has been
low for at least 400 us and then released, it waits 30 us and pulls the line low
for 120 us (presence pulse; DS18B20 tPDHIGH 15-60 us, tPDLOW 60-240 us). It never
drives the line during write slots. The judge records the line with it attached.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. The whole run must end within 27,344,000 clocks (about 547 ms).

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
