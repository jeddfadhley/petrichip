# T55xx downlink on PetriChip (feat-safe) — notes

## Claimed grade: pass

The net (`t55xx.pn`) makes the 125 kHz carrier, the start gap, every bit's
field-on time, the write gaps, the opcode/constant bits (the leading `1`, the
reset `00`, wake's `0`, read's `0`), the field order, and all the waits:
write mode exit plus programming, reset init and power-up.
The host only passes the message's fields:

- channel 1 (header, MSB first), one byte per message, made by packing fields:
  reset `0xC0`, wake `0x80`, write/read `0 | page | password-given | is-write | lock | block[2:0]`
  (lock is 0 for a read);
- channel 0 (stream, MSB first): the password (if given, or for wake), then the data
  (write), each 32-bit value as 4 bytes, most significant byte first.

Host words per message: 1 (reset, read), 5 (wake, read+pw, write), 9 (write+pw).
The limits are 5, 9, 9, 9, 13. finish() writes nothing: it only polls the
header FIFO and the marking (reads are free). Host data bytes go in with `bench.send`,
which waits (by reading STATUS) whenever the 4-byte FIFO is full.

What I decided about "protocol work on the host": packing the cmd type, the
page, "password present", the lock and the block into one header byte counts as
"splitting the fields into bytes as you like". The host does not compute any
wire bit order, opcode or timing. If a judge reads the cmd-type encoding
(the 2-bit `1 1` / `1 0` / `0 x` code) as host help, the grade is
"pass with host help: the host encodes cmd as a 2-bit code in the header byte".

## Resources

- places: 28 of 32
- rows: 39 of 40. 10 of them are delayed (carrier 2, emitter 3, the three
  start/start-gap rows, the programming loop, the reset wait). The other 29 are
  undelayed, so 13 of them spill into timed slots. Correctness does not depend
  on priority: every pair of rows that shares an IN place has opposite
  guards (or uses DONE, which only one waiting place can join at a time).
- counters: 4 (b bytes/field reload 4, n bits/byte reload 8, a block bits reload 3,
  e programming loop reload 7)
- channels: 2 (0 = stream, 1 = header), both msb, no bridge
- pins: pin 8 (uo_out[0]) only, starts low, no `start_high`

## Timing (50 MHz, FC = 400 clocks)

| item | what the net makes | measured, edge to edge | TASK window |
|---|---|---|---|
| carrier | toggles every 200 clocks | 400-clock period (125 kHz) | 100..150 kHz |
| bit `0` field-on | 23 FC gate | 22.5 FC | 16 < t < 31 |
| bit `1` field-on | 55 FC gate | 54.5 FC | 48 < t < 63 |
| write gap | 12 FC - 200 clk gate | 12.00 FC | 8..30 |
| start gap | 16 FC - 200 clk gate | 15.84..16.01 FC (the carrier phase is free when a header arrives) | 10..50 |
| field on before start gap: power-up / after reset | 163.8 + 100 FC | 263.5 FC | >= 192 / >= 256 |
| after read / wake | 100 FC | 99.5 FC | >= 64 |
| after write | 7 x 100 + 100 FC | 799.5 FC | >= 764 |

How it works: the carrier rows `OL -> OH` (inhibited by the gap places `EG`
and `SG`) and `OH -> OL` run all the time. A gap is a marked `EG`/`SG`. The
next rise comes exactly 200 clocks after the gap place clears, so every
field-on time is a whole number of carrier periods minus half a period, and
nothing depends on the alignment (only the start gap varies, by at most 0.5 FC).

Clock budget: about 2.2 M clocks per password write (70 bits + 800 FC), about
0.75 M on average for a mixed set. 20 password writes in a row come to 44.4 M
clocks, which is over the 40 M cap. About 17 such writes in a row fit. I kept
timings near the spec's typical values (24/56 FC) and margins of 4 FC or more,
and did not shorten them to fit that extreme case.

## pncheck (check_text, PRESETS["feat-safe"])

```
states 1158, dead markings 0, pin waits 1
PASS 1-safety, pin-driver exclusion, counter-action exclusion,
     channel-action exclusion, deadlock freedom,
     home-state reachability: home {OL PRS} reachable from every state
```

## How I checked the waveform

- `check_trace.py` (in this folder) is my own decoder, written from TASK.md.
  It reads pin 8 from the `run_handin.py --trace` file and splits the trace
  into field-on runs and gaps (a gap is more than 2 FC with no edge). It
  checks every carrier period, the start and write gaps, and the bit windows.
  It decodes the bits and compares them with the expected command bits for
  each message (built from TASK.md's field order). It also checks that the
  field was on long enough before each start gap (192 / 764 / 256 / 64 FC)
  and after the last command, and that the number of commands matches.
- Message sets (`make_msgs.py`): a hand-made set covering every command, with
  and without password, all-0 and all-1 values, and resets back to back.
  Three random sets of 14 messages, a single reset, and 20 password writes.
  Every set decodes exactly, with every limit met and `host rule: OK`
  (run with `--tail 500000`, as the judge records).
- Negative control: checking a trace against the wrong message list
  gives errors, so the checker is not vacuous.
- `--core plain` (model.py itself) gives a trace byte-identical to the
  fast core on the hand-made set.

## Manual: hard, missing or unclear

- §8.3/§2: it is not said outright whether a row may have a counter guard and
  a counter action on the *same* counter (`when e != 0 ... do dec e`). It works,
  and uart_tx in §10.1 does it, but the table reads as if the two were separate
  limits on separate fields.
- §9.1: `a.symbols["places"]` is padded to 32 entries (`None` for unused
  places), so `len()` reads 32 and not the number of declared places.
  Not documented.
- §3.2/§10.2: the wait rules are exact and enough. I relied on "a ready row's
  age returns to 0" and on an inhibitor on a delayed row restarting the wait,
  which §3.2 implies but does not show with an example for test arcs.
- §7.2: a `load` row that has a long `after` and must wait for a byte
  (`PS -> SGP SG after TPS-1 do load H`) restarts its count when the byte
  arrives. I took that from rule 6 plus §3.2 (not enabled => age 0) and confirmed
  it on the model. An explicit sentence would help.
- §8.4: `23FC` (number before a name multiplies) is handy, and it is documented.
- Unsure: the judge's exact reference point for "field on before each start
  gap". I measured from the first carrier edge after the last gap to the last
  carrier edge before the start gap, and left margins of 6 FC or more
  (reset: 263.5 vs 256).
