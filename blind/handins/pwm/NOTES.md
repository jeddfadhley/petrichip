# PWM fan-control transmitter: notes

## Claimed grade: pass

The net makes every edge and does all of the timing. Per message the host
writes 3 words, all of them the message's fields as given, plus one go byte:

- `COUNTER[A_s]` = duty (1..99), `COUNTER[N_s]` = cycles (1..100), with
  s = message index % 2, which picks the reload-register set;
- one byte (value 0x01, not used) into D0's TX FIFO: this tells the net that a
  message is waiting.

The host computes nothing from the fields. Before it writes set s, it waits
with free reads of D0_CFG until D0's TX FIFO is empty. That means the previous
message has started, so the message before it no longer reads set s. This is
flow control, the same as waiting for space in a FIFO. `finish()` writes
nothing. It reads MARK until the place `DONE` is marked, which happens when the
final rising edge has been driven.

## Timing

- The period is P = 2000 clocks (25.000 kHz at 50 MHz). The high time is
  20·d clocks, so high/period is exactly d/100.
- Each period is timed by its own rows, so every period is exactly 2000 clocks,
  including the periods that start a new message and the last one.
- The first rising edge comes 2 clocks after the first go byte lands. Before
  that the line is low with no edges (`pin PWM = 8 low`, and the default reset
  level is low).
- After the last message, the row `F -> DONE` makes the closing rising edge
  exactly one period after the last rising edge. The line then stays high: DONE
  is terminal.

## Resources (feat-safe)

| | used | limit |
|---|---|---|
| places | 13 | 32 |
| rows | 16 | 40 |
| delayed rows | 4 (`T->T2` after 1996, two duty loops after 19, `F->DONE` after 1) | 24 |
| counters | 4 (A0, N0, A1, N1 = 0, 1, 2, 3) | 8 |
| channels | 1 (D0, only its TX FIFO, as a count of waiting messages) | 4 |
| pins | 8 (uo_out[0]), push-pull | |

## pncheck

`check_text(text, PRESETS["feat-safe"])` reports 317 states, 2 dead markings
(the intended terminal markings `{DONE S0}` and `{DONE S1}`) and 3 pin waits.

- PASS: 1-safety, pin-driver exclusion, counter-action exclusion,
  channel-action exclusion and deadlock freedom.
- FAIL: home-state reachability. This is by design: the net is one-shot (a run
  ends in DONE, and the first message is started from IDLE), so `{IDLE S1}` is
  never reached again.

I added `not PRE` to the rows that end the high phase. This makes pncheck prove
that they never act on the pin at the same edge as `PRE -> T`. In real runs
this guard is never what decides: at the falling edge PRE is always empty.

## How I checked the waveform

`.tmp/check.py` is my own decoder, written from TASK.md. It runs
`kit/run_handin.py` with `--trace`, takes pin 8 (bit 8) and checks these rules:

- the line is low from clock 0, and the first edge is a rising edge;
- there are exactly sum(n) periods plus one closing rising edge, and the line
  ends high;
- every period is 1786..2380 clocks long;
- for every period, high·100 = d·period exactly, with the duty taken in
  message order;
- there are no other edges, the host-word rule is OK, and the run stays under
  10 M clocks.

I ran it on 16 message sets:

- hand-picked edge cases: duty 1 and 99, single-period messages, the TASK.md
  example;
- 16 messages × 100 periods at 99 % (3.25 M clocks);
- 16 single-period messages, the tightest case for host timing;
- random sets.

All passed on the fast core. Three of the sets also passed on `--core plain`
(model.py itself). Each send() uses 3 host words, against a limit of 6.

The host's margin: after a message starts, the host has to write the next
message's set before that message ends, which takes at least 2000 clocks. One
read (up to ~200 clocks) plus three writes (~600 clocks) leaves more than 1000
clocks to spare.

## Hard, missing or unclear in the manual; decisions

- **pncheck and counter reload values (section 9.3).** The manual does not say
  what pncheck assumes a `reload` gives when the host writes the reload
  register. From its output it uses the value declared in the text. So I
  declared non-zero defaults (reload 50 / 1). I also added the `not PRE`
  inhibitor so that the pin-clash proof does not depend on that assumption.
- **Section 6: one counter action per row (sections 2 and 8.3).** "Reload the
  duty" and "count the periods" therefore had to go in separate rows: the
  period count is decremented in the row that ends the high phase.
- **Writing a reload register while the net runs (sections 6 and 9.5).** The
  manual has no rule for this. I assumed a reload copies the register value at
  that edge, and used double-buffering so the host never writes a set that is
  in use.
- **Section 7.2 says `CH empty` cannot tell the end of the messages from a late
  host.** I accepted this: after a message's last period, an empty FIFO means
  finish. That is safe here because the host's margin is large (see above).
- **Edge numbering (sections 3 and 4) was clear.** Rules 1 and 2 of section 4,
  plus the one-clock hop rule (section 10.2), gave the exact arithmetic:
  `T -> T2 after P-4`, a decision hop, a reload hop, then the rise.
- **Deciding the period.** I chose 2000 clocks (25 kHz, the spec's target). It
  makes 20·d an integer for every d, so the duty is exact.
