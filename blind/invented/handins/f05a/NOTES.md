# f05a GAPQUAD-251 sender: notes

## Claimed grade: pass with host help

The host computes the check byte C = S mod 251 in `handin.py`
(`check_byte`) and pushes it after the data bytes, as one extra byte (byte n+1). Everything else comes from the net: the start pulse, the
dibit high runs (d+1)·T, the closing pulses, the MSB-first dibit order, the
framing (4 dibits per byte, the frame end after n+1 bytes) and the idle gaps.
The host also writes the frame's byte count (n+1) into counter `nb`'s
reload register, once per message. That is the message length plus one, not
timing or coding.

Host words per message: 1 (COUNTER reload) + n (data) + 1 (C) = n+2, limit
n+4. No `finish()`.

### Why the check is not on the chip
S = Σ (k+1)(d_k+1) needs, per dibit, adding a position (up to 64) times a
weight (up to 4) into a mod-251 value, and then turning that value into four
dibits before the first check symbol. The chip's counters only do ±1, reload
and test for zero (manual §6, §13: "No arithmetic, ... no checksums"). I
worked through several designs:
- one mod-251 counter fed by a counter-to-counter transfer loop: about
  W·(k+3) clocks per dibit, slower than the line late in a 16-byte frame,
  and the value must still be converted to base-4 digits (about 256 more
  steps) between the last data dibit and the first check dibit (40 clocks);
- computing ahead of the sender through a bridged channel pair: only about
  5 bytes of lead (§7.3, 4-byte FIFOs), and the margins I worked out for
  adversarial data were around 100 clocks, too close to trust;
- storing the whole message first: at most 10 bytes per bridged pair, or
  12 in a chain through a pin, which is less than 16;
- a base-4 digit-vector accumulator with weighted injection: it works on
  paper, but the mod-251 wrap gives an offset of 5 that must be corrected,
  and the rows needed (about 20 for injection control plus 8 for carries)
  together with the sender go over the 40-row budget.
So the honest result is "pass with host help": the host computes C.

## Resources (feat-safe)
- places: 11 (INIT IDLE START ST2 SYM H1 H2 LOW L2 L3 END) of 32
- rows: 15 of 40; delayed rows: 8 of 24 (INIT->IDLE, END->IDLE, ST2->SYM,
  two bit1 branches, H2->LOW, LOW->L2, L2->SYM)
- counters: 2 (nb = bytes left in the frame, reload written by the host;
  dq = dibits left in the byte, reload 3)
- channels: 1 (D0, msb first, end bit = bit 7)
- pins: pin 0 (uio[0]) push-pull, starts high when loaded. Before the load
  it floats, and the pull-up holds it high.

## pncheck (check_text, feat-safe)
5381 states, 0 dead markings. PASS: 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, deadlock freedom, and
home {IDLE}.

## Timing (clock-exact, from the model)
- start pulse: IDLE->START (low) then START->ST2 (1 clock) and
  ST2->SYM `after 158`: 160 clocks.
- high run: SYM branches on bit 7 (bit1: `after 80` = 81 clocks; bit0:
  1 clock), H1 on the next bit (41 or 1), H2->LOW `after 37` (38).
  This gives 40, 80, 120 and 160 clocks exactly.
- closing pulse: LOW->L2 `after 37` (38), then either L2->SYM `after 1`
  (2 clocks), or L2->L3 (1) and L3->SYM/END (1). That is 40 clocks each way.
  L3 loads the next byte in the same row that raises the line. The SYM rows
  test the bit one edge later (§3.5).
- idle gap: END->IDLE `after 899`, so there are at least 901 clocks of high
  before the next start pulse. After the load there are 2000 clocks of high
  (INIT) before the first frame can start, so the capture's first run is
  high and long enough.

## How I checked the waveform
`decode.py` (in this folder) is a strict decoder I wrote from TASK.md: it
checks the first run, start pulses 144..176, symbol classes, closing pulses
30..50, frame end on high >= 400, m, the check, and a cut-off capture. I ran
`kit/run_handin.py ... --trace` on 12 chosen messages and decoded them
(worked examples [180], [1,255], [255,255,255], all-0 and all-255 16-byte
messages, mixed). I also ran 6 random sets of 8..16 messages, 1..16 bytes,
rich in 0x00/0xFF. Every set decoded to exactly the messages sent (MATCH).
The only run lengths seen in frames were exactly 40, 80, 120 and 160. Host
rule: OK, at most n+2 words per message. The first frame's edges match
TASK.md's example (fall 0, rise 160, fall 280, rise 320, ...).

The decoder starts at clock 0, not at setup()'s return. Pin 0 is pulled up
and then driven high, so this is at least as strict.

## Host flow control (decided)
The FIFO is 4 deep and messages are up to 17 bytes. send() first waits
(free reads) until D0's TX FIFO is empty. Then the previous frame has
loaded all its bytes, so it has already taken its reload of nb, and the
reload register can safely be rewritten. send() pushes 4 bytes, then reads
counter nb (free) to see how many bytes the net has loaded, and pushes only
into free slots, so no write is dropped. The line needs a byte at most every
320 clocks, and a push takes about 200, so the FIFO never runs dry inside a
frame (checked with all-zero 16-byte messages back to back). The risk:
if the host were slower than that, the line would stay low and the frame
would be broken. On the model this does not happen.

## Manual: hard, missing or unclear
- §3.2/§10.2: the exact clock count of mixed delayed and immediate hops
  took recounting. The "token at edge k fires at k+N+1" rule was enough, and
  the model confirmed it.
- §6/§13: no way to load a counter from data. A byte count from the FIFO
  is impossible, which is why the host writes the reload register (allowed
  by the task in send()).
- §7.2: there is no "TX FIFO full" data guard and no FIFO fill level. Host
  flow control needs a readable counter (I used nb).
- It does not say whether the end bit stays steady during a delayed row's
  wait when nothing shifts. I assumed it does (it does on the model).
- Unsure: whether passing n+1 via the reload register counts as "host
  help". I think it does not, because it is the message's length. C
  certainly does, hence the grade.
