# f02a: HEXPAIR sender, notes

## Claimed grade: pass

The host gives only the message's values:
- n, the number of symbols, written once to the reload register of counter
  NS (`COUNTER + 4`);
- the 5n payload bits, packed MSB first (symbol by symbol, each symbol bit 4
  first) into ceil(5n/8) bytes pushed into D0's TX FIFO. The last byte is
  padded with zeros, and the net never reads the padding.

That is ceil(5n/8) + 1 host words per message (limit ceil(5n/8) + 4).
finish() writes nothing. The host computes no CRC, no pair codes, no
positions and no timing. Its free reads of MARK only wait until the net is
idle (place IDLE) before the next message's words are written, so a count
in NS's reload register is never overwritten early.

The net does all of the rest: unpacking the bits, the CRC-5 CHECK symbol,
value -> pair code (a, b) = (d div 6, d mod 6), LEAD, the END pair, the
pulse widths, all intervals, and the gap between messages.

## Resources (feat-safe)

| | used | of |
|---|---|---|
| places | 28 | 32 |
| rows | 40 | 40 (all) |
| delayed rows (`after N`, N >= 1) | 8 | 24 |
| counters | 6 (D, E, R, NB, NS, N5) | 8 |
| channels | 1 (D0, msb) | 4 |
| pins | 1 (pin 0, LINE) | |

There are 32 undelayed rows: 16 sit in the immediate slots and 16 spill
into free timed slots. Every delayed row is still in a lower slot than every
undelayed row. The one priority case the net needs (`ST -> CHK after 6`
beats the pump `ST -> ST`) therefore holds.

## How it works (hexpair.pn)

- **Producer.** For each bit (x = D0's end bit, or c4 when sending CHECK),
  one row does `shift D0`, `inc E` if x = 1, and toggles X4 by x. On the
  next edge six immediate rows shift the CRC register (places X4..X0 hold
  c4..c0; after the toggle, f is X4): c4=c3, c3=c2, c2=c1^f, c1=c0, c0=f.
  Then Horner runs: E += 2D (a timed loop drains D every 2 clocks while a
  pump increments E), then E is moved back into D. After 5 bits D = d.
  - For CHECK, feeding x = c4 makes f = 0. The register then shifts the CRC
    out MSB first and is left all zero, ready for the next message's
    "CRC = 31" row.
  - END is `reload D` (35).
- **Emitter.** A slot clock puts a token in SS every 600 clocks.
  - **Slot A** sets D = d+1. In each 100-clock window a pump decrements D up
    to 6 times, and a second pump counts those decrements into R. The a-pulse
    falls in the first window where D reaches 0; that window is a = d div 6,
    and R then holds b = d mod 6.
  - **Slot B** waits R ticks, then pulses.
  - Both slots pulse exactly 9 clocks after their SS token, and a pulse lasts
    40 clocks.
  - LEAD is a slot-B pulse with R = 0.
  - The tokens DFREE and DREADY hand counter D between the two threads.
    After the END a-pulse the producer waits 5000 clocks (`GAP`) before it
    takes a new message.

## pncheck (check_text(text, PRESETS["feat-safe"]))

- The full search does not finish: the counter values make the state space
  too large.
- With `max_states=300000` it reports **FAIL 1-safety** on X1, with the other
  checks INCOMPLETE.
  - Its path fires only some of the six CRC shift rows on one edge.
  - On the chip, all six are immediate rows. They all read P1 and are
    enabled on the same edge, and their IN places don't clash. Any two that
    share an IN place have opposite tests on X4 or X1, so at most one of
    them can be enabled. So they always fire together, and no token lands on
    a kept token.
  - pncheck allows any subset of enabled rows to fire, so for an in-place
    multi-row shift this is a false alarm.
- A copy without the shift rows (for checking only), run with
  `max_states=1.5M`, also reports **FAIL counter-action exclusion** between
  `W2 -> W2` (dec R) and `ENDW -> IDLE` (inc R). This is also a false alarm,
  because the timing rules it out: ENDW fires 5000 clocks after the END
  a-pulse, and the END slot B is over about 1100 clocks after it.
- Safety on the model: no fault bit was ever set in any run (checked in
  `.tmp/margin.py`).

## How I checked the waveform

- I wrote `decode.py`, a strict decoder taken only from TASK.md (all 9
  error rules, interval windows, widths, gaps, CRC). I also printed raw
  edges.
- **Worked example:** for [7, 20] the rising edges relative to LEAD are
  exactly 0 700 1300 2100 2600 3200 3900 4700 5300, and every width is 40.
- **Runs:** `kit/run_handin.py` (feat-safe, `--tail 100000`), on 6 random
  tests of 8-16 messages each (lengths 1..25), plus hand-made ones: all
  32 values, [0]*25, [31]*25, [0], [7], 25..31 and others.
  - Every run decodes to exactly the messages that were sent.
  - Every interval is exactly nominal (0 samples off).
  - Every width is 40, and every gap is 5500.
  - The host rule is OK.
- **Reference model:** one run on `--core plain` (the Python model) gives
  the same result.
- **Deadline slack:** the CHECK, END and symbol values are always ready at
  least 556 clocks before the slot that uses them (`.tmp/margin.py`, host
  pushing as fast as it can).
- **Run length:** a run of 16 messages of 25 symbols took 764,000 clocks
  (measured, including the 100,000-clock tail), well under 16M. It decoded
  exactly.

## Hard, missing or unclear in the manual

- **3.2, 3.3 and 8.6:** I had to work out from rules that are spread out
  that an immediate self-loop (`ST -> ST`) next to a timed exit on the same
  place fires N times before the exit wins, and that a read-arc pump row
  keeps firing on the exit edge. An example of "pump + timed exit" would
  help.
- **9.3:** it isn't said plainly that pncheck lets any subset of enabled
  immediate rows fire. That makes a parallel shift of tokens (several rows
  firing on one edge) always FAIL 1-safety. I found it in pncheck.py's
  docstring.
- **9.3:** pncheck tracks counter values, so a net with several counters
  hits the state bound. The manual doesn't warn about this.
- **13 ("no checksums"):** this is true, but a CRC can be built from places
  (9 rows here). Rows were the real limit: this net uses all 40.
- **3.6 / 5.2:** the 3-edge latency for reading back pins 0-7 is in section
  4, rule 7. I didn't need it in the end.

## Decisions I was unsure about

- **Message length through a counter reload register.** I took n to be part
  of the message's values (TASK.md allows COUNTER writes in send()). It
  costs 1 word. The alternative, an in-band length, would cost rows I don't
  have.
- **Waiting for the net to be idle.** send() waits (reads only) until the
  previous message, including its gap, is done. The next message's LEAD then
  comes about 5500 samples after END: at least 3000 is needed, and "about
  5000" is suggested.
- **Packing the bits.** Packing the 5-bit values into bytes is not line
  coding. It is the same payload bits, in order.
