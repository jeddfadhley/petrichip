# Task: SD card bus (SD mode) host, command line, on Chronium (Round 5)

**Protocol.** Secure Digital memory card bus, SD mode (not SPI mode). Public spec:
https://www.sdcard.org/downloads/pls/ (SD Specifications Part 1, Physical Layer
Simplified Specification, "PLS"; sections 4.4, 4.5, 4.6.1, 4.7.2, 4.7.4, 4.9, 4.12, 6.4.1,
6.8). You have no network; the facts below are the ones the judge relies on.

**Your role.** The host: you drive CLK and send command tokens on CMD to one card,
which answers on CMD. No data transfers (DAT lines are not used).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CLK on pin 8 = uo_out[0] (only you drive it). CMD on pin 0 = uio[0]: shared with
the card, pulled up. Drive it only while you send your own token; release it otherwise,
because the card pulls it low for its 0 bits. Leave the other pins alone.

**Settings fixed for this test.** Whole session at the identification-mode clock:
f_OD at most 400 kHz (PLS 6.8). The trace starts at card power-up.

**One message.** A dict `{"cmd": c, "arg": a}`: c = command index (int, one of 0, 2, 3, 7,
8, 9, 10), a = the 32-bit argument (int, 0..0xFFFFFFFF), sent exactly as given (it
already holds the right RCA / check pattern). Example: `{"cmd": 8, "arg": 0x1AA}`.
**Payload bits of one message:** 38 (6 index bits + 32 argument bits).

**What one message must put on the wire.** One 48-bit command token on CMD (PLS 4.7.2),
MSB first: start bit 0, transmission bit 1 (host), command index [45:40], argument
[39:8], CRC7 [7:1], end bit 1. CRC7 (PLS 4.5): generator x^7 + x^3 + 1, register
starting at 0, over the 40 bits start..argument. The card samples CMD on the rising
CLK edge. Then keep CLK running while the card answers (PLS 4.4: the card can only
answer on clock edges), and only then the next message.

**The other side.** One card (PLS 4.7.4, 4.9). It checks start, transmission and end bits
and the CRC7; a bad token gets no answer (PLS 4.6.1), nor does a CMD8 whose argument bits
[11:8] are not 0001b, nor a CMD7/9/10 whose argument [31:16] is not its RCA. Otherwise:
- CMD0: no response.
- CMD2, CMD9, CMD10: 136-bit response (R2). CMD3: 48-bit R6. CMD7: 48-bit R1b (no busy). CMD8: 48-bit R7.
- Every response starts with a 0 start bit, ends with a 1 end bit, MSB first. Its start
  bit comes N_CR = 2..64 CLK cycles after your end bit (exactly 5 for CMD2) (PLS 4.12);
  the delay varies from response to response. The card changes CMD after a falling
  CLK edge (output delay up to 50 ns, PLS 6.8).

**Timing limits the judge checks.** Counted in rising CLK edges ("cycles"):
- CLK frequency <= 400 kHz (PLS 6.8, f_OD): every CLK period, rising edge to rising
  edge, at least 2.5 us = 125 chip clocks. Slower, or pauses, are allowed.
- Setup/hold of CMD around the rising CLK edge (PLS 6.8, t_ISU, t_IH >= 5 ns): CMD
  may not change in the chip clock in which CLK rises.
- Power-up (PLS 6.4.1): before the first command at least 74 CLK cycles with CMD high,
  and the first start bit at least 1 ms after the trace starts.
- N_RC >= 8 (PLS 4.12): at least 8 CLK cycles between a response's end bit and the
  next command's start bit (not counting either). N_CC >= 8: the same after a command
  without response (CMD0).
- After the last command/response at least 8 more CLK cycles (PLS 4.4).

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. Here "on the wire" means its response and the 8 trailing cycles too.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
