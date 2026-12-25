# DCF77 on PetriChip (feat-safe, 1 kHz clock)

## Claimed grade: **pass**

The net makes every mark, the minute gap, the BCD coding of minute, hour, day,
weekday, month and year, all three even parities, the constant bits (second
0 = 0, second 20 = 1) and Z2 = not cest. The host passes only the fields, as
plain binary:

- D0 FIFO, 3 bytes: `special[7:0]`, `special[13:8] | call<<6 | dst_announce<<7`,
  `cest | leap_announce<<1` (the fields packed into bytes, nothing computed).
- Counter V's reload register (`COUNTER+2`), 6 words: minute, hour, day,
  weekday, month, year, each the field value as given.

That is 9 host words per message (the runner's limit is 10), and 0 in finish().

**What the host does besides writing fields (please judge whether this counts
as host help):** V has only one reload register, so the host writes the next
field into it only after the net has taken the previous one. It finds this
out by reading MARK (reads are free) and waiting for the field-identity place
(FM, FH, FD, FW, FMO, FY) that the net marks once it has taken a field. The
window for each write is 3 s or more. The host does no timing or coding of
the signal: if a write came late, the net would send the old value. It would
not change the timing.

## Resources (feat-safe: 32 places, 40 rows, 24 timed, 8 counters, 4 channels)

- Places: 31 of 32.
- Rows: 40 of 40. 16 are delayed (16 of 24 timed slots). The 24 undelayed rows
  fill the 16 immediate slots and 8 timed slots. No row relies on priority
  between undelayed rows. Every case where priority matters is a delayed row
  against an undelayed row, and delayed rows always take the lower slots.
- Counters: 7. S = marks left in the minute (reload 59), N = bits left in the
  FIFO byte (8), V = field value (written by the host), K = units before a
  decimal carry (9), B = the BCD value being sent, H = B/2 while halving,
  W = bits left in the field (reload 7, used for the minute).
- Channels: 1 (D0, lsb, TX only).
- Pins: DATA = 8. Pins 0 (BITP) and 1 (PARP) are driven by the net and read
  back as 1-bit scratch storage. BITP holds the next bit and PARP the running
  parity. Pins 0-7 are the only pins a net can read back (manual 5.1).
  **Choice I wasn't sure of:** these two uio pads change during the run. TASK.md
  only specifies pin 8, so I assumed other pins are not judged.

How it works:
- **Timing** (7 rows). A second timer `SECT -> TK after 995` is started at each
  mark start. The mark rows need TK, RDY (a bit is ready) and MEND (the last
  mark has ended). They read BITP to choose 100 or 200 ms. They have `after 3`,
  so the pin read-back (3 edges) has settled. When S = 0 the skip row runs one
  second without a mark (second 59). The lead-in is a normal mark: the init
  row sets S = 1, so the lead-in counts as second 58.
- **Producer.** It works one bit ahead and waits on `not RDY`:
  - Seconds 0-20 come from the D0 bytes. `BITP data D0, shift D0` sends them.
    Z2 is `BITP toggle` on the cest bit.
  - BCD: B = V + 6 per decimal carry. The +6 comes from a delayed row
    `after 6` racing a self-loop `inc B`.
  - Each bit is then the remainder of halving B into H (H is copied back).
  - Field widths: the row that moves to the next field has `after w`. It races
    `LE -> LE do inc W`, so W = w with one row per field.
  - Parity: the mark row toggles PARP on each 1. Second 20 sets it so that it
    is even at second 21. P1, P2 and P3 copy PARP into BITP after a 3-clock
    read-back wait.
- Worst-case slack (measured): the next bit is ready at least 601 clocks
  before its mark is due.

## pncheck (check_text on feat-safe)

```
states 5005460, dead markings 0, pin waits 137707
PASS 1-safety, pin-driver exclusion, counter-action exclusion,
     channel-action exclusion, deadlock freedom,
     home-state reachability: home {TK MEND F0 LE} reachable from every state
```
It takes about 100 s.

## How I checked the waveform

- I wrote my own decoder from TASK.md, `.tmp/decode.py` (not part of the
  hand-in). It reads the `run_handin.py --trace` file and checks:
  - mark count = 1 + 59 per message, and the first mark at or after clock 3000;
  - every mark is 100 or 200 (±1) clocks;
  - mark-to-mark spacing is 1000 (±1), and 2000 after the lead-in and after
    each second 58;
  - every second's bit, against an encoder written separately from the net:
    BCD lowest weight first, even parity, Z2 = not cest.
- Messages: an extreme pair (all fields at maximum, special 16383, then all
  at minimum), 5 × 12 random valid dates, and a single message.
- Result: all OK, every mark exactly 100/200 and every spacing exactly
  1000/2000. The host rule was OK in every run.
- The traces from `--core plain` and the C core were identical.
- `.tmp/slack.py` measured the timing margin and found no faults.

## Hard, missing or unclear in the manual

- **Section 13 vs section 1/8.6:** 40 rows is the binding limit. The manual
  doesn't say that undelayed rows spilling into timed slots still sit *above*
  every delayed row. I worked it out from 8.6 rule 3 ("remaining free timed
  slots" come after rule 2), and I needed it for the race rows.
- **Section 3.2:** "A self-loop on another row does not disturb the wait" is
  what makes the race trick (`P -> Q after n` against `P -> P do inc X`, which
  adds exactly n) work. The manual doesn't present this as a pattern; it
  would be a useful entry in section 11 for "add a constant to a counter".
- **Section 6:** there's no way to load a constant other than a counter's
  own reload value, and a counter has only one reload register. Turning
  binary into BCD and working out per-field bit counts was the hard part.
- **Section 4 rule 7 / 5.1:** using driven uio pins as 1-bit storage (toggle,
  `data CH`) saves many rows. The 3-edge read-back delay means every row
  that reads such a pin needs `after 3`. The manual gives the delay but
  doesn't suggest this use.
- **Section 9.3:** pncheck allows any delay, so it reports a PINCLASH between
  "mark ends" and "next mark starts" unless they are ordered by a token. I
  added MEND for this.
- **Unclear:** whether host reads used as flow control (waiting on MARK before
  writing a COUNTER reload register) are fine under TASK.md "Host". I decided
  yes: the reads are free and the words written are the plain fields.
- The bench note says one register access takes about 200 clocks. At 1 kHz
  that is 0.2 s per write and about 50 s to load. The first mark is therefore
  near clock 52,000, well after the required 3 s.
