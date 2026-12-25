# Task: Microwire controller for a 93LC46B EEPROM on Chronium (Round 5)

**Protocol.** Microwire (National Semiconductor) as used by the 93LC46B, a 1 Kbit x16
serial EEPROM. Spec: Microchip data sheet DS21749 "93AA46A/B/C, 93LC46A/B/C, 93C46A/B/C
1K Microwire Compatible Serial EEPROM" (https://www.microchip.com/en-us/product/93LC46B):
Table 1-2 (AC characteristics), Section 2 (start condition, data protection), Table 2-2
(x16 instruction set), Section 3 (READ, EWEN, EWDS, ERASE, ERAL, WRITE, WRAL).

**Your role.** The controller (master): you drive CS, SK and DI; the EEPROM drives DO.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CS on 8 = uo_out[0]; SK on 9 = uo_out[1]; DI (data into the EEPROM) on 10 =
uo_out[2]; all idle low. DO (data out of the EEPROM) on uio pin 0, driven only by the
EEPROM, pulled up when released (you may read it; never drive it).

**Settings fixed for this test.** 93LC46B, x16 organisation, Table 1-2 column
2.5 V <= VCC < 4.5 V (a 3.3 V system): SK at most 2 MHz.

**One message** (`msg`, a dict) is one instruction:
`{"cmd": "EWEN"}`, `{"cmd": "EWDS"}`, `{"cmd": "ERAL"}`, `{"cmd": "WRAL", "data": d}`,
`{"cmd": "ERASE", "addr": a}`, `{"cmd": "WRITE", "addr": a, "data": d}`,
`{"cmd": "READ", "addr": a, "words": n}`, with a in 0..63, d in 0..65535, n in 1..4.
Example: `{"cmd": "WRITE", "addr": 63, "data": 43690}`. The first message is EWEN.  
**Payload bits of one message:** 8 (opcode + address field) + 16 if it has `data` + 2 for READ.

**What one message must put on the wire** (Section 2, Table 2-2, Section 3). Exactly one
CS-high period per message: CS rises with SK low; SK pulses; CS falls with SK low. The EEPROM
samples DI on each SK rising edge. The first SK rising edge clocks the start bit (DI = 1; no
leading zero clocks in this test), then 2 opcode bits, 6 address bits, all MSB first:
READ 10 A5..A0; WRITE 01 A5..A0; ERASE 11 A5..A0; EWEN 00 11XXXX; EWDS 00 00XXXX;
ERAL 00 10XXXX; WRAL 00 01XXXX (send every X as 0). WRITE and WRAL then clock
16 data bits D15..D0, MSB first. READ then clocks 16 x `words` more SK pulses
with DI held low (sequential read; the EEPROM shifts data out on DO; you need not
use it). No other SK pulses while CS is high. Clocks per message: 9, or 25 for
WRITE/WRAL, or 9 + 16 x words for READ.

**Timing limits the judge checks** (Table 1-2, 2.5-4.5 V column), while CS is high and between:
- SK period >= 500 ns (FCLK <= 2 MHz); SK high >= 250 ns (TCKH); SK low >= 200 ns (TCKL).
- CS high to first SK rising >= 100 ns (TCSS); SK low when CS falls (TCSH >= 0).
- CS low between two CS-high periods >= 250 ns (TCSL).
- DI stable >= 100 ns before (TDIS) and >= 100 ns after (TDIH) each SK rising edge.
- Erase/write cycle (Sections 3, Table 1-2): after WRITE or ERASE (TWC 6 ms), ERAL
  (TEC 6 ms) or WRAL (TWL 15 ms), sent while writes are enabled (after EWEN and
  before EWDS), the device is busy from CS falling for up to that maximum; the
  next instruction's start bit must not be clocked earlier. Ready/busy polling
  (CS high with no SK pulses, DO low = busy, high = ready) is allowed.
- The whole run must fit in 10,000,000 clocks (200 ms).

**The other side.** A 93LC46B model: DO released while CS is low; READ data on DO (a dummy 0,
then D15..D0 per word); while busy, CS high shows DO low, then high when ready. Its
erase/write cycles last exactly the maximum times above; writes sent after EWDS are ignored.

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
