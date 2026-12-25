# TLC5620 on PetriChip (feat-safe): notes

## Claimed grade: **pass**

The net makes every CLK, DATA, LOAD and LDAC edge. Per message the host pushes
the three fields as given, one byte each (3 host words, limit 6):
`dac` into D0_FIFO, `rng` into D1_FIFO, `value` into D2_FIFO. The host does no
bit work: no packing, shifting or masking beyond `& 0xFF`. `finish()` makes no
writes. It only reads (TX-empty flags and MARK) until the net is idle again.

## Resources (tlc5620.pn)

| Item | Used | feat-safe limit |
|---|---|---|
| Places | 12 (IDLE P1 SK B1 B1L B2 B2L R0 B3 VL VH LD) | 32 |
| Rows | 14 | 40 |
| Delayed rows | 9 | 24 |
| Immediate rows | 5 | 16 |
| Counters | 2 (k = 0, reload 6: discards dac bits 7..2; n = 1, reload 8: value bits) | 8 |
| Channels | 3 (D0 `msb` dac, D1 `lsb` rng, D2 `msb` value) | 4 |
| Pins | CLK 8, DATA 9, LOAD 10, LDAC 11 (LDAC is set low by the `pin` line and never changes) | |

How it works: `IDLE` waits for the value byte with `load DV`. The value byte is
pushed last, so once it is there the dac and rng bytes are there too. Next it
loads the dac byte and shifts it 6 times with no pin action, so A1 sits at bit 7.
Then come A1 and A0 from D0, RNG from D1 (bit 0 of an `lsb` channel), and D7..D0
from D2 in a counted loop. Each bit is put on DATA at the same edge as the CLK
rise. CLK falls H = 30 clocks later and rises again with the next bit 30 clocks
after that. After the last fall, LOAD goes low 30 clocks later and stays low for
30 clocks. CLK idles low.

Timing at 50 MHz: CLK high 600 ns and low 600 ns, a period of 1.2 µs (0.83 MHz).
tsu(DATA) = tv(DATA) = 600 ns. Last fall to LOAD fall is 600 ns. tw(LOAD) is
600 ns. LOAD rise to the next word's first CLK fall is at least 2 µs. One word
takes about 730 clocks. 16 messages took 71,614 clocks in total, including the
load of about 49,000 clocks and the 1,000-clock tail, against a limit of
2,000,000. All the times are `const`s at the top of the net.

## pncheck (check_text, feat-safe)

33 states, 0 dead markings, 3 pin waits (waiting for a byte in IDLE, and so
on). Every check PASSes: 1-safety, pin-driver exclusion, counter-action
exclusion, channel-action exclusion, deadlock freedom, and home `{IDLE}`
reachable from every state.

## How I checked the waveform

I wrote `check_tlc5620.py` from TASK.md, independently of the net. It reads the
`run_handin.py --trace` file and:
- decodes 11 bits per word on CLK falling edges, A1 A0 RNG D7..D0, and
  latches each word on a LOAD falling edge;
- compares the words with the messages, in order;
- checks tsu and tv of DATA (at least 3 clocks), tw(CLKH) and tw(CLKL) (at
  least 3), falling-to-falling and rising-to-rising spacing anywhere in the
  trace (at least 50 clocks), tsu(CLK-LOAD) and tsu(LOAD-CLK) (at least 3),
  tw(LOAD) (at least 13), no CLK fall while LOAD is low, LDAC never high, and
  exactly 11 bits before each LOAD fall.

Runs: 16 messages (the edge cases 0/0/0, 3/1/255, 2/1/170 and 1/0/85, plus 12
random ones) and a single message. Both decode correctly with no violations,
and the host rule is OK. The `--core plain` (model.py) trace is byte-identical
to the default C core. To test the checker itself I changed an expected value
and shortened one CLK-high pulse to 2 clocks. It flagged both.

## Hard, missing or unclear, and decisions

- **Start-up level** (sections 5.3 and 9.5). I kept the default reset, so all
  pins are low until `load()`. That writes PIN_OUT and brings LOAD high (CLK
  stays low). With `start_high` I would get a CLK fall at load time while LOAD
  is high, a fake bit. With the default reset the only artefact is LOAD rising
  once at load, with no CLK fall before it. I decided that is harmless:
  nothing is latched without a LOAD falling edge.
- **Splitting the fields.** TASK.md lets the host split fields into bytes but
  forbids protocol work. Packing `dac<<1|rng` into one byte would save a word,
  but it is arguably bit assembly. So I spent one byte per field and let the
  net discard the unused bits. 3 words is still inside the limit of 6.
- **Section 3.5.** `load` and `data` in one row send the old bit. So RNG goes
  out from a separate hop (`B2L -> R0 after H-2`, then `R0 -> B3`), and the
  `H-2` makes up for that hop (section 10.2).
- **Section 7.2.** The manual has no guard for "TX FIFO non-empty" other than
  a `load` row. That is why the value byte is pushed last and loaded first:
  its presence means the whole message is there.
- **Section 9.3.** pncheck says nothing about timing, so the 1 MHz and
  setup/hold limits rest only on the model trace and my checker.
- Nothing else was unclear. The manual covered everything this net needs.
