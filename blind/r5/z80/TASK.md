# Task: Zilog Z80 CPU bus generator on Chronium (Round 5)

**Protocol.** Zilog Z80 CPU external bus. Public spec: Zilog UM0080 *Z80 CPU User Manual* (https://www.zilog.com/docs/z80/um0080.pdf), chapter "Timing" (figures Instruction Opcode Fetch, Memory Read or Write Cycles, Input or Output Cycles); Zilog PS0178 *Z84C00 Z80 CPU Product Specification* (https://www.zilog.com/docs/z80/ps0178.pdf), AC Characteristics, 4 MHz (Z84C0004) column, parameter numbers as there. You have no network; the facts below are the ones the judge relies on.

**Your role.** The whole bus as a logic analyser sees it: the CPU's clock and strobes, and on the data bus the bytes the CPU writes and the bytes memory/I/O return in read cycles. No other device is attached.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** /M1 = pin 0, /MREQ = 1, /IORQ = 2, /RD = 3, /WR = 4, CLK = 5 (uio 0-5; active-low strobes, pulled up, so they are inactive until driven; drive them high or low as you like). Pin 6 unused. D0 = pin 7 (uio 7), D1..D7 = pins 8..14 (uo_out[0..6]). No address bus, /RFSH, /WAIT or /HALT.

**Settings fixed for this test.** 4 MHz-grade Z80 (Z84C0004): CLK period >= 250 ns, so at most 4 MHz (12.5 chip clocks is not a whole number: pick your period). /WAIT is inactive: no wait states except the automatic one in I/O cycles.

**One message.** One Z80 instruction as its machine cycles, in order: a Python list of `[kind, byte]`, kind one of `"M1"` (opcode fetch), `"MR"` (memory read), `"MW"` (memory write), `"IR"` (I/O read), `"IW"` (I/O write); byte 0-255 is the data-bus value of that cycle. 1 to 6 cycles per message. Example (`LD (IX-2),5Ah`): `[["M1",221],["M1",54],["MR",254],["MR",90],["MW",90]]`. The messages are real instructions (every prefix, immediates, displacements, operand reads/writes, I/O); the last message of every test is a lone NOP fetch `[["M1",0]]`.
**Payload bits of one message:** 11 per cycle (8 data bits + 3 bits of kind).

**What one message must put on the wire** (UM0080 Timing). Every cycle starts with a T1 clock rising edge; T-states are clock periods, high then low. Between cycles (and between messages) any whole number of idle T-states with all strobes high is allowed, and the clock may stop at either level (no maximum period).
- **M1 (4 T):** /M1 low at T1 rise; /MREQ and /RD low at T1 fall; /M1, /MREQ, /RD high at T3 rise; then the refresh pulse: /MREQ low at T3 fall, high at T4 fall. Opcode on D0-D7 sampled at T3 rise.
- **MR (3 T):** /MREQ, /RD low at T1 fall; high at T3 fall; data sampled at T3 fall.
- **MW (3 T):** /MREQ low at T1 fall; /WR low at T2 fall; /MREQ, /WR high at T3 fall.
- **IR / IW (4 T: T1, T2, automatic wait TW, T3):** /IORQ and /RD (IR) or /WR (IW) low at T2 rise; high at T3 fall; IR data sampled at T3 fall.
- No other strobe movement anywhere. A strobe combination names a cycle (/M1+/MREQ+/RD fetch, /MREQ+/RD memory read, ...), so a cycle must never show another cycle's combination: at the end of M1, /M1 must not rise before /MREQ and /RD.

**Timing limits the judge checks** (PS0178, 4 MHz; "after edge" means 0 ns up to the maximum, never before the edge):
- CLK: period >= 250 ns between equal edges (#1), high >= 110 ns (#2), low >= 110 ns (#3).
- /MREQ low <= 85 ns after its clock edge, high <= 85 ns after (#8, #9, #12); /MREQ low pulses >= 220 ns (#11), high between pulses >= 110 ns (#10).
- /RD low <= 95 ns after the T1 fall (#13), <= 85 ns after the T2 rise (I/O); /RD high <= 85 ns after its edge (#14).
- /M1 low and high <= 100 ns after the rise (#19, #20).
- /WR low and high <= 80 ns after its edge; /WR low pulse >= 220 ns.
- /IORQ low <= 75 ns after the T2 rise, high <= 85 ns after the T3 fall.
- Read data stable from 35 ns before the T3 rise (M1, #15) or 50 ns before the T3 fall (MR, IR) until /RD has gone high (hold 0, #16).
- Write data (MW, IW) stable from 150 ns after the T1 fall until the end of T3 (next rising edge).
- All strobes inactive (high) from the first recorded clock.

**The other side.** None: no device replies; you drive every line.

**Host.** Your handin.py defines `async def setup(bench)` (load and start firmware, set idle pin levels; it does not see the messages), `async def send(bench, msg)` (called once per message, in order) and optionally `async def finish(bench)` (return when the last message is on the wire). In send() the host may write at most ceil(payload bits / 8) + 4 words to the chip per message, and finish() at most 4; reads are free. Host words carry the message's fields as given (split into bytes or words as you like): no line coding, bit timing, checksums or other protocol work on the host, and no writes to pin registers or pin configuration after setup(). Pins move only by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model at this clock, records every pin on every clock, and checks the recording with an independent decoder of this protocol and the limits above. It then reruns the same hand-in on the chip's RTL. You get one hand-in; there is no second.
