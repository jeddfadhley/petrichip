# Task: TI TLC5620 quad 8-bit DAC, serial write, on Chronium (Round 5)

**Protocol.** Texas Instruments TLC5620C/TLC5620I quadruple 8-bit DAC, serial
interface. Public spec: https://www.ti.com/lit/ds/symlink/tlc5620.pdf (datasheet
SLAS081: "Principles of operation / Data interface", Table 1 serial input decode,
Table 2 output voltage, "Recommended operating conditions" timing requirements
at VDD = 5 V, figure "LOAD-controlled update (LDAC = low)").
You have no network; the facts below are the ones the judge relies on.

**Your role.** The controller (microcontroller side) writing to one TLC5620.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins** (all outputs, driven only by the chip, push-pull):
CLK on 8 = uo_out[0]; DATA on 9 = uo_out[1]; LOAD on 10 = uo_out[2];
LDAC on 11 = uo_out[3].

**Settings fixed for this test.** LDAC is held low for the whole test (the
"LOAD-controlled update" mode: each LOAD pulse updates the addressed DAC output
at once). All four REF inputs are 3.3 V. CLK at most 1 MHz (see limits).

**One message.** A dict `{"dac": d, "rng": r, "value": v}`: d = 0..3 selects
DAC A, B, C, D; r = 0 or 1 is the RNG (range) bit, output = REF x value/256 x (1 + RNG)
(Table 2); v = 0..255 is the 8-bit code. Example: `{"dac": 2, "rng": 1, "value": 170}`.
**Payload bits of one message:** 11 (2 address + 1 RNG + 8 value).

**What one message must put on the wire** (Data interface, Table 1):
- One 11-bit word, first bit first: A1, A0, RNG, D7 ... D0 (code MSB first).
  A1 A0 = 00 -> DAC A, 01 -> B, 10 -> C, 11 -> D.
- While LOAD is high, each bit is presented on DATA and taken by the DAC on a
  **falling edge of CLK** (11 falling edges per word).
- After the last bit, LOAD is pulsed low then high again: the falling edge of
  LOAD transfers the word to the addressed DAC (LDAC is low, so the output
  updates). No CLK falling edge while LOAD is low.
- Idle between words: LOAD high, LDAC low, CLK not toggling.
- Messages go out in the order send() receives them, one word each.

**Timing limits the judge checks** (Recommended operating conditions, VDD = 5 V;
measured on the 20 ns clock grid, so "50 ns" means at least 3 clocks):
- tsu(DATA-CLK) >= 50 ns: DATA stable for 50 ns before each CLK falling edge.
- tv(DATA-CLK) >= 50 ns: DATA stays valid for 50 ns after each CLK falling edge.
- tw(CLKH) >= 50 ns and tw(CLKL) >= 50 ns: CLK high and low pulse widths.
- CLK frequency <= 1 MHz: consecutive CLK falling edges at least 1000 ns
  apart, and consecutive rising edges likewise (anywhere in the trace).
- tsu(CLK-LOAD) >= 50 ns: last CLK falling edge to LOAD falling edge.
- tsu(LOAD-CLK) >= 50 ns: LOAD rising edge to the next CLK falling edge.
- tw(LOAD) >= 250 ns: LOAD low pulse width.
There is no minimum clock rate; slower is fine within the length limit below.

**The other side.** One TLC5620. It never drives any line; no replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. The whole run (about 8-16 messages) must finish within
2,000,000 clocks.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
