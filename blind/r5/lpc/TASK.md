# Task: LPC host (I/O and memory read cycles) on Chronium (Round 5)

**Protocol.** Intel Low Pin Count (LPC) Interface Specification, Revision 1.1 (Aug 2002):
https://www.intel.com/content/dam/www/program/design/us/en/documents/low-pin-count-interface-specification.pdf
(ch. 2 signals; ch. 4 START, CYCTYPE+DIR, ADDR, TAR, SYNC, DATA fields; ch. 5 memory and I/O read cycles).
LPC's AC timing is PCI's: PCI Local Bus Spec. Rev. 2.2, sec. 4.2.3.1 (Table 4-5, clock) and 4.2.3.2 (Table 4-6).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The LPC host: you generate LCLK and LFRAME#, and run read cycles against one peripheral.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** LAD[0..3] on uio pins 0..3 (LAD[0] = pin 0): shared with the peripheral, pulled up, so a
released line reads 1. LFRAME# (active low, idles high) on 8 = uo_out[0]. LCLK on 9 = uo_out[1]. No other pins are used.

**Settings fixed for this test.** LCLK = 12.5 MHz: 4 chip clocks per period, high for exactly 2
chip clocks, low for 2 (33 MHz is not a whole number of chip clocks; PCI allows any LCLK up to 33 MHz).
You may stretch a low phase (PCI lets the clock stop only low), never a high phase. Receivers sample
LAD and LFRAME# on the rising LCLK edge. Edge placement (fixed): LAD changes only while LCLK is low;
LFRAME# changes only on the 2nd chip clock of a high phase (one chip clock after a rising edge).

**One message.** A dict `{"cycle": "io" | "mem", "addr": int}`: an I/O read (addr 0..0xFFFF) or a
memory read (addr 0..0xFFFFFFFF). Example: `{"cycle": "mem", "addr": 0xFFFFFFF0}`.
**Payload bits of one message:** 1 (cycle type) + 16 for "io" or + 32 for "mem" (17 or 33).

**What one message must put on the wire.** One complete LPC read cycle per message, in order. Per LCLK
clock (the value at its rising edge; nibble bit k on LAD[k]):
1. START (ch. 4): LFRAME# low, LAD = 0000 (start of cycle for a target). LFRAME# may stay low
   for several clocks; the value on the last of them counts.
2. CYCTYPE+DIR: LFRAME# high from here on; LAD = 0000 for I/O read, 0100 for memory read.
3. ADDR: 4 clocks (I/O, 16 bits) or 8 clocks (memory, 32 bits), most significant nibble first.
4. TAR, 2 clocks (host to peripheral): you drive 1111 for the first, then release LAD.
5. Peripheral: SYNC 0000 (ready) for 1 clock, DATA 2 clocks (low nibble first), TAR 2 clocks
   (1111, then released). You keep LCLK running and LFRAME# high until after its last TAR clock.
The next cycle's START may come on the very next clock or later. Between cycles LFRAME# is high,
LAD released (reads 1111); LCLK may run or be stopped low.

**Timing limits the judge checks** (from the first rising LCLK edge to the end of the recording):
- LCLK: every high phase exactly 2 chip clocks, every low phase at least 2 (setting above; PCI 2.2
  Table 4-5: Tcyc >= 30 ns, Thigh/Tlow >= 11 ns, clock stopped only low).
- Setup/hold (PCI 2.2 Table 4-6: Tsu >= 7 ns, Th >= 0): LAD may change only while LCLK is low;
  LFRAME# only one chip clock after a rising edge (while LCLK is still high).
- Every cycle runs to its end (LPC 1.1 ch. 5): all 12 (I/O) or 16 (memory) clocks after START,
  with LFRAME# high throughout (asserting it earlier aborts the cycle).

**The other side.** One peripheral model on LAD. It samples on rising LCLK edges, answers every
I/O or memory read with START 0000 as in step 5 (no wait states), and changes LAD only on falling
edges. It ignores other cycle types (the bus then stays 1111). You need not read the data it returns.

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
