# S/PDIF transmitter on PetriChip (feat-safe)

## Claimed grade: **pass**

The net makes every bit and every edge on pin 8: the UI timing, biphase
mark coding, the Z/X/Y preambles, the 192-frame block (Z every 192 frames),
channel status (bits 2, 25, 32, 33, 35), U = 0, the parity bit and the
closing transition. The host only passes message fields:

- each audio word as 3 bytes, LSB byte first, into D0_FIFO (6 words a frame);
- the validity flag into counter 3's reload register (COUNTER+3), one word,
  only when it differs from the previous message's;
- in send #0 only, one byte into D1_FIFO, which starts the stream after the
  first 4 audio bytes are queued.

Words per message: 6F (+1 if V changes, +1 in send #0), limit 6F+5.
finish() writes nothing; it waits for the closing transition.

The host does no protocol work, but it does **plan its writes on the clock**.
The FIFO holds only 4 bytes, and with no reads the host cannot see it fill, so
handin.py works out from the fixed UI tick schedule when the net loads each
byte. It then times each burst so that every word lands after the byte four
places ahead has left the FIFO, and before the net needs it. It times the V
write so that it lands between the net's validity reload for the last frame
of the previous message and the reload for the first frame of this one. This
depends on the chip's timing matching the model clock for clock, which the
brief says it does. Three constants were measured on the model with
`.tmp/calib.py`: the first tick comes 7 clocks after load() returns, a word
lands 193 + 128·i clocks after its burst starts, and a burst of n words takes
76 + 128·n clocks. Every planned edge has an 8-clock margin. In all the runs
below the smallest slack was 8 clocks for FIFO room (as designed), 261 clocks
for a byte deadline, and 384 / 474 clocks for the V window.

## Resources (spdif.pn)

- Places: 32 of 32.
- Rows: 36 of 40, all pinned with `@` (slots 0-34 and 39).
- Delayed rows: 2 (the ticker, slots 0 and 1).
- Counters: 8 of 8: c ticker, w preamble skip, n bits per byte, v validity,
  g2 / g23 / g7 / gz block sequencer.
- Channels: 2. D0 carries audio. D1 carries the start byte.
- Pins: 8 (LINE) only.

## How it works

- **Ticker.** `TM -> TM T`, with `not T` and `after 6` or `after 7`, gives a
  UI of 8 clocks six times and then 9 clocks once. That is 57 clocks per 7 UI,
  or 8.142857 clocks a UI: +594 ppm, inside the ±1000 ppm limit. Every row that
  changes the line consumes or reads T, so every transition falls on
  "tick edge + 1". The UIs follow the 8/9 pattern, worst deviation 0.43
  clock. A sink row `T -> -` in slot 39 eats ticks nobody used (before the
  start and after the end).
- **Coder.** One token walks through the preamble (Q0..Q3, QS), then 27 time
  slots through A (slot start: toggle) and B (mid: toggle if the bit is 1).
  The audio bits come from D0's end bit and are shifted out LSB first. The
  NB1..NB3 tokens load bytes 1 and 2 and then enter the V/U/C phases. Then
  comes the P slot.
- **Parity without counting.** The line is always low before a preamble, and
  every preamble leaves it low. So P's mid row just drives the line low: if
  the line is high after P's start transition, that drive is the P = 1
  transition; if it is already low, there is no transition (P = 0). Slots 4-31
  therefore always carry an even number of ones.
- **Preambles.** The main token makes the line high at UI0 and low at UI3. A
  pulse token placed at the previous P mid, in PW2 (X), PW1 (Y) or PW0 (Z),
  walks a 3-step chain while the token in PRE2 is there. It makes the line
  high for exactly one UI, at UI6, UI5 or UI4.
- **Block and channel status.** Counters are decremented on every subframe
  (g2, g7, g23) or every frame (gz) by coder rows that always fire. A chain
  EA..EZ, together with the counters, re-arms them at the frame boundaries
  before frames 2, 25, 32, 33, 35 and 0. Those frame boundaries mark CS (C = 1
  in both subframes) or choose PW0 (Z).
- **Start.** The line is low from reset. `IDLE T -> Q1` (UI0 high) needs a
  byte in D1. The idle time before the stream is the ~50,000-clock load.
- **End.** At UI1 of every subframe, `Q1 T -> - when D empty` stops the coder
  if no audio byte is left. The last thing the coder does is UI0's rising
  transition, 1 or 2 UI after P, and the line then stays high.

## What pncheck says

- **Full net, `check_text(text, PRESETS["feat-safe"])`:** INCOMPLETE even at
  10 M states. The eight 8-bit counters, four of them free-running, make the
  state space too large.
- **Same net with every reload set to 1 (`.tmp/small.py 1`):** 185,388 states.
  PASS for 1-safety, PINCLASH, counter-action exclusion, channel-action
  exclusion and deadlock freedom.
- **Same net with every reload set to 3:** 628,872 states, same results.
- **Home state:** FAIL in both, by design. The stream is one-shot and never
  returns to IDLE.

So safety is only proven on these reduced copies. They have the same places,
rows and arcs; only the counter values differ. Guards only test for zero, so
I expect the full net to behave the same, but that has not been proved.

## How I checked the waveform

`decode.py` (in this folder) is my own decoder, written from TASK.md. It
checks:

- the idle time before the stream;
- every pulse is 1, 2 or 3 UI;
- each 64-UI subframe: the preamble type (Z on frame 0 of each block, X, Y),
  a transition at the start of every slot, the audio LSB first, V, U = 0, C
  against the bit set, even parity;
- the frame count, and the closing transition at the right UI;
- the mean UI in ppm;
- jitter: the largest deviation from a least-squares UI fit in every 8192-UI
  window, sliding by 2048 UI. A least-squares fit can only overestimate the
  minimax deviation, so this errs on the strict side.

Results:

- **Bare model** (`.tmp/direct.py`): 1, 30 and 400 frames OK.
- **`kit/run_handin.py`, fast core:** 45 message sets, all "host rule: OK"
  and decoder OK. They were 40 random sets (12 messages, 200-400 frames),
  plus 12 × 1 frame with V alternating, 12 × 2 frames, 40/1 alternating,
  10 × 40 frames, and a mixed edge set. All showed +593 to +602 ppm and
  0.43-0.44 clock of jitter.
- **Plain core** (`--core plain`): one 209-frame set gave a trace identical
  to the fast core's.
- **Negative tests** (`.tmp/neg.py`): the decoder catches a flipped audio
  LSB, a flipped audio MSB, a wrong V, a missing frame, an edge moved by 3
  clocks, and a missing closing edge.

## Hard, missing or unclear in the manual

- **Row budget (sections 1 and 13).** This drove the whole design. I first
  counted about 45 rows. Things that saved rows: parity by driving the line
  low; consuming T so that a test arc is freed; byte-index places instead of
  a byte counter; free-running counters re-armed by the event rows.
- **Section 3.2 does not spell out how an inhibitor on the row's own output
  affects its age.** `not T` keeps the ticker 1-safe for pncheck, but the
  edge on which T is marked resets the age. That adds one clock: `after N`
  gives a period of N+2. I worked this out and measured it.
- **Section 9.3 does not say how pncheck explores.** It is any subset of
  enabled rows, with delays free, which I read in pncheck.py. Free-running
  counters make the full net INCOMPLETE. The manual gives no advice on
  checking nets with large counters.
- **Section 7.2 / 9.5: there is no way to read how full a TX FIFO is** (only
  empty or full), and a read costs about 200 clocks. With a 4-byte FIFO at
  about 174 clocks a byte, the host has to plan its writes on the clock. The
  manual gives no landing-time formula for burst words; I measured it.
- **Section 8.6.** With more than 16 undelayed rows, automatic placement puts
  rows into timed slots ahead of the earlier ones. So I pinned every row with
  `@`. Priority matters for `Q1 ... when D empty` over `Q1 -> Q2`, for the
  event rows over the default boundary row (slot 34), and for the sink last.

## Decisions I was unsure about

- **The +594 ppm rate.** I chose it over the exact 53-in-384 pattern because
  it takes 2 rows and 1 counter. It is legal, with 406 ppm of margin.
- **Validity through a counter reload register**, timed by the host (writes
  to it are allowed in send()). The alternative would have needed a length
  byte or a validity byte per frame.
- **The start byte in D1.** It is a host write that is not a message field.
  The budget allows it (4 spare words), and it carries no protocol data.
- **The end check at UI1 uses "D empty".** This assumes the host is never
  late. The planning guarantees that, but a host that fell behind would end
  the stream early instead of breaking it.
- **Channel status bits are exactly TASK.md's list.** Bit 0 = consumer and
  bits 28-29 = Level II are 0.
