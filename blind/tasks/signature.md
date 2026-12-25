# Task: signature-analysis stimulus (circuit under test) on PetriChip (Round 5)

**Protocol.** Signature analysis, Hewlett-Packard 5004A style. Public spec: HP Journal, March 1977,
Gordon & Nadig, "Hexadecimal Signatures Identify Troublespots in Microprocessor Systems"
(https://www.hpl.hp.com/hpjournal/pdfs/IssuePDFs/1977-03.pdf); HP Application Note 222,
"A Designer's Guide to Signature Analysis" (START/STOP/CLOCK gating); HP 5004A Operating &
Service Manual, Section I, Table 1-1 "Specifications" (timing). No network: these facts are what the judge relies on.

**Your role.** The circuit under test: you drive START, STOP, CLOCK and DATA into a signature
analyser (the judge), which shows a 4-character signature for each measurement window.

**Chip clock.** 50 MHz (one clock = 20 ns). Net timing must be right at this clock.

**Pins** (outputs only). START on 8 = uo_out[0]; STOP on 9 = uo_out[1]; CLOCK on 10 =
uo_out[2]; DATA on 11 = uo_out[3]. All four must be low from the start of the run until you
begin the first window (they start low, or high after reset(start_high=True): manual, section 5.3), and low again between windows.

**Settings fixed for this test.** Analyser edge selections: START rising, STOP rising, CLOCK
rising. DATA high = 1. Clock rate is yours to choose within the limits below.

**One message.** A dict `{"bits": N, "data": [b0, b1, ...]}`: N is 1..4096, `data` holds
ceil(N/8) ints 0..255. The window's DATA bits, in time order, are b0 bit 7, b0 bit 6, ...,
b0 bit 0, b1 bit 7, ... (MSB first), the first N of them; the unused low bits of the last byte
are 0. Example: `{"bits": 10, "data": [0xA5, 0x40]}` = 1,0,1,0,0,1,0,1,0,1.
**Payload bits of one message:** N (one per DATA bit in the window).

**What one message must put on the wire** (HPJ 1977; AN 222). The analyser looks at START,
STOP and DATA only at rising CLOCK edges. Each message is exactly one window:
- The window opens at the first rising CLOCK edge at which START is high, START having been
  low at the previous rising CLOCK edge. DATA at that edge is the window's first bit.
- Each further rising CLOCK edge takes one more DATA bit, until the first rising edge at
  which STOP is high, STOP having been low at the previous rising edge (and low at the edge
  that opened the window). That edge closes the window; its DATA is not taken.
- So a window of N bits has exactly N rising CLOCK edges from the opening edge up to, not
  counting, the closing edge. Changes of START while the window is open are ignored.
- Before the next window, START must be seen low at a rising CLOCK edge (after the close) and
  STOP low at a rising edge before the closing edge of that next window. DATA outside windows
  is don't-care, but CLOCK edges outside windows still count for the START/STOP rules.
- Windows in message order, one per message, nothing extra. The analyser's 16-bit register
  (x^16+x^12+x^9+x^7+1, HPJ 1977) starts from zero in every window; every bit counts.

**Timing limits the judge checks** (HP 5004A manual, Section I, Table 1-1):
- CLOCK: maximum rate 10 MHz (rising edge to rising edge at least 100 ns), and every high and
  every low pulse at least 50 ns wide, inside or outside windows.
- Setup time 20 ns: START and STOP at every rising CLOCK edge, and DATA at every rising edge
  inside a window, must not have changed within the 20 ns (one chip clock) before that edge,
  i.e. not on the very chip clock on which CLOCK rises. Hold time is 0 ns: they may change on
  the chip clock after the edge.
- No minimum clock rate in the spec (static operation), but the whole run must end within
  20,000,000 chip clocks (all messages together hold at most about 11,000 bits).

**The other side.** None: the analyser only listens.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
your net, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by your net.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
