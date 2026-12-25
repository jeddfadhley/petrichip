# Morse keyer on PetriChip (feat-safe): notes

## Claimed grade: pass with host help

**What the host computes:** the lookup from character to Morse elements, and
nothing else. For each character, `send()` pushes one byte into D0's TX FIFO.
The byte is the element pattern with a sentinel bit: a 1, then one bit per
element (dot 0, dash 1), first element most significant. So `a` (.-) is 0b101
= 0x05, `@` (.--.-.) is 0b1011010 = 0x5A, and a space is 0x00. From message 2
on, `send()` first pushes one 0x00 byte: that is the word space between two
messages. That makes len(msg)+1 host words per message (the limit is
len(msg)+4), plus 0 in finish(). The host does no timing, no element lengths
and no gap work: every key-down and key-up and how long it lasts comes from
the net.

**Why this is not a plain "pass".** TASK.md wants the table on the chip, with
the host sending character codes. I could not fit that into 40 rows:
- The table has 51 entries with no usable structure (only the digits are regular).
- I minimised it as logic: each of the 7 output bits of the sentinel code is
  a sum of products over the 8 input bits, and the 205 invalid byte values
  are treated as don't-cares (`.tmp/qm.py`, Quine-McCluskey and greedy cover).
  That needs **59 distinct product terms**, each testing 3 to 5 bits. One
  product term needs at least one row. The letters alone need 28.
- The keyer below already uses 10 rows. Turning a byte into bits that rows can
  test costs about 8 to 16 more (one or two rows per bit, sections 3.5 and
  11). Each row can test only 2 places without using up their tokens, 2 pins,
  1 counter and 1 data bit (section 2), which adds more rows.
- A decision tree on the bits (two rows per node, about 50 nodes) is worse.
- The chip has no memory to hold a table (section 13: "no packet memory"). The
  4×5 bytes of FIFOs and shift registers, and the 8 reload registers, hold too
  little. They could also only be filled by the host.

So under the strict reading the on-chip table **does not fit (rows)**. What I
hand in is the strongest honest alternative. Every timing and signalling part
of the protocol is in the net and has been checked, and only the
character-to-pattern lookup is on the host. If host help is not acceptable,
read this hand-in as "does not fit: rows (the 51-entry character table)".

## Resources (morse.pn)
- Places: 6 of 32 (`IDLE* SCAN NEXT ON UP SPC`)
- Rows: 10 of 40, of which 5 have a delay (slots 0-4) and 5 are immediate
  (slots 24-28)
- Counters: 1 (`c`, reload 7). Channels: 1 (D0, msb first, filled from pin 9,
  which is never driven).
- Pins: KEY = pin 8 = uo_out[0], declared `low`. Pins 8-14 start low after
  reset, because setup() does not call `reset(start_high=True)`. So the line
  is low from reset.

How the net works: `IDLE` loads a byte and reloads `c`=7. `SCAN` shifts out
the leading zeros and counts each one down on `c`. When it reaches the
sentinel, `c` equals the number of elements. If `c` reaches 0 with no
sentinel, the byte was 0x00, a word space, and the net goes to `SPC`. `NEXT`
keys down. `ON` keys up after U (if the end bit is 0) or 3U (if it is 1),
then shifts and counts down. `UP` waits for the element space, or for the
letter space once `c == 0`. `SPC` adds the extra 4U of a word space. The bits
shifted in are never tested: each byte gets exactly 8 shifts, and the last
one is never read. So the level on pin 9 does not matter.

Hop compensation (section 10.2): element space `after U-2`, because one
immediate hop follows. Letter space `after 3U-7`: the next character takes 4
fixed hops plus 1 to 6 leading-zero hops. Word space `after 4U-10`.

## pncheck (check_text, PRESETS["feat-safe"])
```
states 31, dead markings 0, pin waits 16
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {IDLE}
```

## How I checked the waveform
`.tmp/check.py` is a decoder I wrote from TASK.md, independent of the hand-in:
- It reads the `--trace` file and splits pin 8 into high and low intervals.
- It matches each interval to its nearest nominal length (1, 3 or 7 units,
  U=600 clocks) and flags any that is off by more than 5%.
- It decodes the elements with the TASK.md table.
- It checks that the line is low at the start and at the end, and compares
  the text with the messages joined by single spaces.

Runs (`kit/run_handin.py morse ... --preset feat-safe --trace`):
- `.tmp/m1.json`: 4 messages that hold every character in the set, `é` among
  them, and the TASK example. **MATCH, 0 bad intervals.** Measured:
  - dot 600 (exactly), dash 1800 (exactly)
  - element space 600 (exactly)
  - letter space 1798-1803 (limit 1710-1890)
  - word space, inside a message and between messages, 4198-4203 (limit
    3990-4410)
- 3 random sets of 8 messages (`.tmp/gen.py`, seeds 1-3): all MATCH, host rule
  OK.
- The same run with `--core plain` (sw/petri/model.py itself) gives a trace
  identical to the default fast core.
- The host-word rule was OK in every run: len+1 writes per message, 0 in
  finish().

## What I found hard, missing or unclear in the manual
- **No lookup or ROM facility (sections 2, 13).** The manual never says how a
  net would turn a data byte into one of many constant patterns. Section 13
  lists "no arithmetic, no packet memory", but a task that needs a character
  table has nothing to use except one row (or more) per entry. A sentence in
  section 13 such as "a table of N entries costs at least N rows, or one row
  per product term" would have saved the analysis.
- **Section 3.3 and section 2:** a row can test places without taking their
  tokens only through its 2 test arcs. Every other place it tests is an IN
  place, and IN places make rows conflict (the lower slot wins). This limits
  parallel product-term rows, but the manual only says it indirectly.
- **Section 7.1:** the bit that `shift` fills from an undriven pin 8-15 is
  stated only in the `pins_in` helper of section 9.1 ("0 if not driven"). I
  designed the net so that this bit never matters.
- **Section 9.5:** `MARK` reads are described clearly. I use one (a free read)
  in finish() to wait until the net is back in `IDLE`.
- I found no errors. The timing rules in section 4 and the hop arithmetic in
  section 10.2 gave the right lengths on the first run.

## Decisions I am unsure of
- That "pass with host help" is an allowed result when TASK.md says the
  character table must live on the chip. I decided on it, and declared it, in
  preference to handing in nothing that works.
- The word space between messages comes from one extra 0x00 byte pushed at
  the start of messages 2 and later. It is one of the 4 slack words, and the
  net does all of its timing.
- `é` is taken as the character U+00E9. Since the host does the lookup, how
  it would be coded on the wire never arises.
