# cJTAG (IEEE 1149.7 OScan1) probe transmitter — notes

## Claimed grade: **pass**

The net makes every wire event on its own: the reset escape (8 edges), the
selection escape (6 edges), the 12 activation bits, TLR -> RTI, and for each
message the whole TAP walk with OScan1 packets (nTDI, TMS, TDO released). The
host only passes the message's fields as they are given:

| field | how it goes in | host words |
|---|---|---|
| `len` | written as is into the reload register of counter `n` (COUNTER+2) | 1 |
| `tdi` | its ceil(len/8) bytes, LSB byte first, into D0_FIFO | ceil(len/8) |
| `ir`  | one byte (0 or 1) into D1_FIFO; this starts the scan | 1 |

So ceil(n/8)+2 words per message, against a limit of ceil((n+8)/8)+4 =
ceil(n/8)+5. finish() writes nothing. The host does no inverting, no TMS, no
bit timing: the net inverts TDI (two rows on `D0 bit1`/`bit0`), counts the
bits and picks TMS 1 for the last one.

Host waiting (reads only, which are free): send() first polls MARK until the
net sits in `IDLE` with both TX FIFOs empty (so the new `len` cannot reach the
counter's reload register before the previous scan has used it), pushes up to
4 data bytes, then the `ir` byte, then the rest, polling STATUS "D0 TX full"
before each. finish() waits for `IDLE` too, so TCKC is low at the end.

## Resources (feat-safe)

- Places: 29 of 32
- Rows: 33 of 40. Delayed rows: 8 (the TCKC high/low rows, and 6 for the start
  and the two escapes). 25 undelayed rows: 16 in immediate slots, 9 spill into
  timed slots (8.6). No row's correctness depends on priority: every pair of
  rows sharing an IN place has exclusive conditions (pncheck ignores priority
  and passes).
- Counters: 4 (`e8` reload 8, `e6` reload 6 for the escapes, `n` scan length
  from the host, `b` bits left in the current byte, reload 8)
- Channels: 2 (D0 TDI bytes lsb-first, D1 the `ir` header byte). `in` pin left
  at TMSC; the shifted-in bits are never used.
- Pins: TCKC = pin 8 (uo_out[0]), TMSC = pin 0 (uio[0]), started driven high.

## Timing chosen (50 MHz, all in `const`s)

- TCKC high 10 clocks (200 ns), low 10 clocks (200 ns), period 20 = 2.5 MHz
  (limit 10 MHz). It is this slow on purpose: one TDI byte lasts 24 TCKC
  cycles = 480 clocks, while the host needs ~400 clocks per byte (STATUS read +
  push), so the 4-byte FIFO never runs dry inside a 128-bit scan.
- TMSC changes 1 clock after TCKC falls (an immediate row after the fall row),
  so it is stable 9 clocks before each rise and never changes while TCKC is high.
- Escapes: TCKC high, TMSC toggles every 3 clocks (60 ns), 3 clocks from rise
  to first edge and from last edge to fall. TCKC low 10 clocks before the
  reset escape and 9 between the escapes.
- Whole 16-message tests: about 0.09–0.17 M clocks (limit 4 M).

## pncheck (check_text, PRESETS["feat-safe"])

    states 2453, dead markings 0, pin waits 293
    PASS 1-safety, pin-driver exclusion, counter-action exclusion,
         channel-action exclusion, deadlock freedom,
         home-state reachability (home {IDLE})

## How I checked the waveform

- `.tmp/check.py SEED COUNT`: makes random messages (IR 2..32, DR 1..128 with
  edge lengths 1, 7, 8, 9, 15–17, 63–65, 127, 128, all-0 and all-1 values),
  runs `kit/run_handin.py ... --preset feat-safe --trace`, rebuilds every clock
  from the trace and checks, from TASK.md: TCKC low at start and end; high >= 2,
  low >= 2, rise-to-rise >= 5 clocks; TMSC equal on the 2 samples before each
  rise; 1st high period >= 8 TMSC edges, 2nd exactly 6, >= 2 clocks between
  rise/edges/fall, no change at the escapes' fall; no other TMSC change while
  high; the 12 activation bits; whole 3-bit packets; TDO bits read 1; then a
  1149.1 TAP state machine over the TMS bits (no Pause, ends in RTI) collects
  the shifted nTDI bits (inverted, LSB first) and compares the scans with the
  messages. 13 seeds x 16 messages: no errors, host rule OK.
- `.tmp/stress.py`: 16 long scans (128-bit DR / 32-bit IR) on the plain Python
  core (`--core plain` equivalent): no host-rule problem, TMSC drive is **off**
  at all 1369 TDO rising edges (truly released, not just driven high), and the
  only rise-to-rise gaps are 20 (normal), 31/36 (the escapes) and the idle gaps
  between messages — no stall inside a scan.

## Hard, missing or unclear in the manual; decisions

- 3.5 / 8.3: no "inverted data" pin action, so nTDI uses two rows branching on
  `D0 bit1` / `bit0` (the 11 "branch on the next data bit" pattern). Fine, but a
  note that inversion needs this would help.
- 6: counters can only be compared with 0 and loaded only from a reload
  register; the manual does not say outright that the host may change a reload
  register while the net runs and what the timing is (5.x "same-edge rules" do
  not list COUNTER). I relied on the host write landing before the `ir` byte
  (which triggers the `reload`) because the writes are sequential, and the host
  waits for IDLE first.
- 8.6: with 25 undelayed rows, 9 spill into timed slots; I made every
  conflict exclusive so the priority does not matter, as 8.6 advises.
- Decision: TMSC change one clock after the fall that ends the selection
  escape (TASK.md forbids the change on the *same* clock as that fall only).
- Decision: after activation I send no TMS=1 packets, just one TMS=0 packet
  (TASK.md allows 0 or more), and in non-shift packets nTDI is 1 (any value
  allowed).
- Decision: between messages TMSC is driven high (the TDO bit left it released;
  the level on the wire is 1 either way).
- Decision: `len` goes to the counter reload register as is (a field "as
  given"), so the net decrements before testing for the last bit.
- 9.3: pncheck reports deadlock freedom about the loose model; IDLE waiting for
  a byte counts as a "pin wait", as documented.
