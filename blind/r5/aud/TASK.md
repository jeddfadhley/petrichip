# Task: AUD branch-trace transmitter on Chronium (Round 5)
**Protocol.** Renesas/Hitachi AUD (Advanced User Debugger), branch trace mode.
Public spec: Renesas SH7058 Hardware Manual, REJ09B0046 (renesas.com, SH7058
documentation): section "Advanced User Debugger (AUD)" (pin functions, branch
trace mode, output formats) and "Electrical Characteristics", AC
characteristics, AUD timing. You have no network; the facts below are the
ones the judge relies on.

**Your role.** The microcontroller's AUD in branch trace mode: it outputs each
branch destination address to a debugger, which only listens.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.
**Pins.** All driven only by the chip: AUDCK on 8 = uo_out[0]; AUDSYNC
(active low) on 9 = uo_out[1]; AUDATA0 on 10 = uo_out[2], AUDATA1 on 11,
AUDATA2 on 12, AUDATA3 on 13 = uo_out[5]. A nibble on AUDATA has AUDATA3 as
its most significant bit.

**Settings fixed for this test.** Branch trace mode; AUDCK 12.5 MHz.
**One message.** One branch destination address: a Python int, 0 to
0xFFFFFFFF, in branch order. Example: `0xFFFF8A3C`.
**Payload bits of one message:** 32 (the address).

**What one message must put on the wire.** (AUD section, branch trace mode.)
- AUDCK is a free-running clock output for the whole run (before, between and
  after messages); the debugger samples on the AUDCK rising edge.
- With nothing to output, AUDSYNC is high and AUDATA = 0011 (not ready).
- One address output: one AUDCK cycle with AUDSYNC high and a command on
  AUDATA giving the size of the address that follows: 1000 = 4 bits,
  1001 = 8 bits, 1010 = 16 bits, 1011 = 32 bits. Then AUDSYNC low for exactly
  1, 2, 4 or 8 cycles, one address nibble per cycle, lowest nibble first
  (A3-A0, then A7-A4, ...). Then AUDSYNC high again (0011, or straight away
  the next command).
- Size: compared with the previously output address, only the lower 4 bits
  are output if the upper 28 bits are equal, else only the lower 8 if the
  upper 24 are equal, else only the lower 16 if the upper 16 are equal,
  else all 32. A branch to the same address again uses 4 bits. The first
  message has no previous address: always 32 bits. Every message is output
  once, in order; nothing else is output.

**Timing limits the judge checks.** (AUD section; AC characteristics, AUD timing.)
- AUDCK: every cycle 80 ns (4 chip clocks) from its first rising edge to the
  end of the recording, no stretched or missing cycles; high and low time
  each at least 0.4 x cycle (32 ns, so 2 clocks each). It must keep running
  after the last message (the recording continues a while after finish()).
- AUDSYNC and AUDATA are output on the AUDCK falling edge: they may change
  only while AUDCK is low (never in a clock where AUDCK is high), so they are
  stable from at least 20 ns before to 40 ns after each rising edge.
- With AUDSYNC high at a rising edge, AUDATA is 0011 or one of the four
  commands; AUDSYNC is low only for the address nibbles of a command.
  Before AUDCK first rises the pins are not checked.

**The other side.** None: the debugger only receives; there is no reply.
**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host (choosing
the output size is protocol work), and no writes to pin registers or pin
configuration after setup(). Pins move only by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
