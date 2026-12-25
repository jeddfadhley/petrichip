# Task: pulse-counter driver (count pulses + active-LOW clear) on Chronium (Round 5)

**Protocol.** A pulse train into a standard synchronous binary counter with an
asynchronous active-LOW master reset, as on the 74HC161/74HC163 family
(Nexperia/NXP 74HC161 data sheet: pin description, function table, dynamic
characteristics: recovery time /MR to CP). There is no other protocol spec;
the facts below are the ones the judge relies on. You have no network.

**Your role.** The pulse source: you drive the counter's clock input (CP)
and its clear input (/MR). A logic analyser on both lines reads back the count.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CP (count input) on pin 8 = uo_out[0]; /MR (clear, active LOW) on
pin 9 = uo_out[1]. Both are driven only by the chip (push-pull outputs).

**Settings fixed for this test.** Counting edge: LOW-to-HIGH on CP (data
sheet: the counter advances on the rising clock edge). Clear: /MR LOW clears
the count to 0; asserting it is the HIGH-to-LOW edge on /MR (function table).
Idle levels: /MR HIGH (not cleared), CP LOW. No count width limit is observed:
the reader counts every rising edge since the last clear.

**One message.** An `int` N, 1 <= N <= 65535: the number of pulses to count.
Example: `300`.
**Payload bits of one message:** 16 (the width of the count field).

**What one message must put on the wire.** In this order:
1. A clear: /MR goes LOW (the count becomes 0), stays LOW at least one
   clock, and returns HIGH.
2. Exactly N pulses on CP: each one a rising edge (counted) and a return to
   LOW. Every level lasts at least one clock. Pulse widths and spacing need
   not be regular.
3. Nothing else: no extra CP rising edges and no /MR edges until the next
   message's clear.
After message k the reader must have seen counts 1, 2, ..., N_k, then the
next clear. Messages follow each other in the order send() receives them.
At power-up (before your setup) both outputs may sit LOW; that is a held
clear and is fine, as long as no CP rising edge happens during it.

**Timing limits the judge checks.**
- No CP rising edge while /MR is LOW (function table: /MR LOW overrides the
  clock and holds the count at 0).
- Recovery time /MR -> CP (dynamic characteristics, t_rec): the first CP
  rising edge after a clear must come at least one clock (20 ns) after /MR
  has returned HIGH; a CP rise in the same clock as the /MR release fails.
- The whole recording must end within 10,000,000 clocks (0.2 s). The draw
  contains up to about 95,000 pulses in total, so keep each pulse period
  (and each clear) within 1 us (50 clocks) and you fit with 2x margin.

**The other side.** None: the counter and the logic analyser only listen.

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
