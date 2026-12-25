# rc_encode (EV1527 encoder) on PetriChip feat-safe

## Grade claimed: **pass**

The net produces all the signalling: every edge, every 1T/3T width, the sync
and the 31T sync low. The host only splits the message fields into bytes and
pushes them into D0's TX FIFO. That is 4 host words per message, against a
limit of 7. `finish()` makes no writes: it reads `D0_CFG` and `MARK` until
the FIFO is empty and the net is back in `Q0`.

Host bytes per message: `code & 0xFF`, `(code >> 8) & 0xFF`,
`(code >> 16) & 0xF`, `data & 0xF`. That is the 20-bit code field cut into
bytes, plus the data field as given. I kept code[19:16] and data in separate
bytes rather than packing them into one byte, so that no fields are merged on
the host.

## Resources (rc_encode.pn)
- Places: 14 of 32 (Q0, X0a, X0b, X1a, X1b, X2, X3, SY1, SY2, E, A, B, C,
  DONE).
- Rows: 15 of 40: 6 delayed (timed slots 0-5) and 9 immediate (slots 24-32).
- Counters: 2. `n` (counter 0, reload 4) counts the bits of a nibble. `k`
  (counter 1, reload 31) counts the T units of the sync low.
- Channels: 1 (D0, lsb, used only to send).
- Pins: 8 (DOUT = uo_out[0], declared `low`). No other pin is driven.

## How it works
- **Nibble engine.** Each bit is four rows:
  - `E -> A`: high.
  - `A -> B` after T-1: `DOUT data D`, `shift D`, `dec n`.
  - `B -> C` after 2T-1: low.
  - `C -> A` after T-1: high, for the next bit.

  So a 0 is high for 1T and then low for 3T, and a 1 is high for 3T and then
  low for 1T. A single row `data` action needs no branch. T = 17500 clocks.
  After 4 bits, `C -> DONE` (after T-3) hands back to the sequencer.
- **Sequencer.** It runs 6 nibbles: byte 0 low and high nibble, byte 1 low
  and high, byte 2 low, byte 3 low. Each step reloads `n`, and loads the next
  byte where one is needed. This gives the order C0..C19, then D0..D3.
- **Sync.** The sync is high for 1T. Then a loop `SY2 -> SY2 after T-1, dec k`
  keeps the line low for 31 x T. The 31T is too long for one 16-bit DELAY.
- **Next word.** After the sync, `Q0` waits for the next message's first
  byte. The `load` guard (rule 6) holds the line low as long as needed.

## pncheck (`check_text`, feat-safe)
118 states, 0 dead markings, 4 pin waits. Every check passes: 1-safety, no
PINCLASH, counter-action exclusion, channel-action exclusion, deadlock
freedom, and home {Q0}.

## How I checked the waveform
I wrote `check_trace.py`, an independent decoder written from TASK.md. It
reads the trace from `run_handin.py` and checks the following:
- DOUT starts low and ends low, and pins 9-14 never move.
- Each pulse is classified with the ±10 % limits: a 1T pulse must be
  0.9-1.1 T and a 3T pulse 2.7-3.3 T.
- After 24 bits comes a sync: high for 1T, then low for at least 27.9 T.
- The number of words equals the number of messages, and all 24 bits of each
  word match.

Test runs on the reference model (`run_handin.py`, preset feat-safe):
- **18 messages, fast core.** All-zero, all-one, both alternating patterns,
  single-bit code values (bit 0 and bit 19), the TASK example, and random
  messages: PASS.
- **24 random and edge messages, fast core:** PASS. This took 54.5 M clocks,
  so I had to run with `--max 60000000`.
- **2 messages, `--core plain` (the Python model.py):** PASS.
- **Decoder self-test:** with one code bit deliberately flipped in the
  message list, it reports the mismatch.

Measured widths: high 17500 or 52500 clocks, which is exact. Low widths are
17499/17500 and 52499/52500, the 1-clock difference coming from the extra
hop at nibble boundaries. The sync low is 542,503 clocks (31T + 3) when the
next byte is waiting. The host rule is OK in every run: 4 words per send and
0 in finish.

## Hard, missing or unclear
- **Run length (not a manual issue).** One code word takes 128T = 44.8 ms =
  2.24 M clocks, so about 26 messages fit in 60 M clocks. I take it that the
  judge sizes its message count to fit. The runner's default `--max` of 50 M
  is lower than TASK.md's 60 M.
- **Section 13.** It says a delay is "at most 65,536 clocks". With
  `after 65535` that is 65,536 clocks of waiting, which is consistent with
  3.2, but the wording is easy to misread. 3T = 52500 fits in one row; 31T
  needed the counter loop.
- **Section 3.5 / 7.1.** The manual does not say what fills the shift
  register on an lsb `shift` when the channel has no `in` pin (pin 0 by
  default). It does not matter here, because only the low bits are ever
  sent.
- **Kit docstring.** It does not say whether `bench.send` waits for FIFO
  room for free. The code shows that it polls STATUS (reads only), and I
  rely on that to apply backpressure across messages.

## Decisions I was unsure of
- **Sync low length.** I used exactly 31T (the datasheet's 124 clocks). Only
  hop clocks are added on top, so it is above the judge minimum of 27.9T.
- **Gap between words.** After the sync low I add no extra idle time. The
  next word starts as soon as its first byte is in the FIFO.
- **Packing.** I chose not to pack code[19:16] and data into one byte (3
  words would also fit), so that the host passes the fields as given.
