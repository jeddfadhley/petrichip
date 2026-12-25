# IEEE-488 controller-talker on PetriChip (feat-safe)

## Claimed grade: pass

The net (`gpib.pn`) produces all the signalling: ATN, EOI, DIO1-8 and the three-wire
source handshake on DAV, following NRFD/NDAC. Per message the host writes
`len(cmd)`, `len(data)` and the `end` flag (0/1) into the reload registers of
counters C, N, E, then pushes the cmd bytes and the data bytes into D0's TX FIFO
unchanged. That is `len(cmd)+len(data)+3` words; the limit is `len(cmd)+len(data)+5`.
The only thing the host "computes" is the two lengths (message framing, as manual 7.2
advises: "send the length first and count the bytes"). It does no bit work, no
inversion and no timing. If the judge counts the lengths as host help, the grade is
"pass with host help (host passes len(cmd) and len(data) as counter reloads)".

## Resources

- Places: 19 of 32 (IDLE S1 S2 CL DA DB B0-B8 TW DV REL X)
- Rows: 32 of 40; delayed rows: 1 (`B8 -> TW after T1-1`, T1 = 110 clocks = 2.2 us)
- Counters: 3 (C = cmd bytes left, N = data bytes left, E = END flag)
- Channels: 1 (D0, lsb first, so bit 0 goes to DIO1 first)
- Pins: NRFD 0 and NDAC 1 are never driven (`z`, only guarded). DAV 2, EOI 3, ATN 4 and
  DIO1-3 (5-7) are open-collector style: `low` for true, `release` (pull-up) for false.
  DIO4-8 (8-12, uo_out) are push-pull `high`/`low`. `setup()` calls
  `bench.reset(start_high=True)` so the DIO4-8 pads are high (false) from clock 0.

## How the net works

Per byte: `load` (the first byte of a message in `IDLE -> S1`, which also reloads C, N, E
over S1, S2) → classify (`C != 0`: cmd byte, ATN low, dec C; otherwise a data byte: ATN
release, dec N, and EOI low if N is now 0 and E != 0) → eight bit stages B0-B7, two rows
each (`D0 bit1` → line low, `D0 bit0` → line high/released, both `shift D0`) → T1 wait of
110 clocks → `TW -> DV when NRFD high do DAV low` → `DV -> REL when NDAC high do DAV
release` → next cmd byte, next data byte, or end of message (`X -> IDLE` releases EOI and
ATN, two clocks after DAV went false). So the lines change only after DAV is false.
ATN and EOI are never true together: EOI is set only on a data byte (ATN already released
by the same classification, one clock earlier) and released at the end of the message.

## pncheck (check_text, PRESETS["feat-safe"])

```
states 3844, dead markings 0, pin waits 2816
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom, PASS home-state {IDLE}
```

## How I checked the waveform

`check_gpib.py` (in this folder) runs `handin.py` through `kit/blindkit.run` (the judge's
glue, same host-word rule) on the bench with a model of the listeners' combined acceptor
handshake as TASK.md describes it (NRFD true 1-5 clocks after DAV true, NDAC false
25-400 clocks later; NDAC true 1-5 clocks after DAV false, NRFD false 15-2500 clocks
later; random). It records every pin on every clock and checks: DAV/EOI/ATN high at
clock 0; ATN and EOI never true together; DIO/ATN/EOI unchanged for the 100 clocks
before each DAV true, during DAV true and on the clock DAV goes false; NRFD false when
DAV goes true; NDAC false when DAV goes false; decoded bytes (inverted DIO, bit 0 =
DIO1), their ATN and EOI equal to the expected sequence of all messages; ATN false
between messages; bus idle at the end. 12 seeds, 6-15 random messages each (0-8 cmd,
0-96 data, empty cmd, cmd-only messages, the TASK.md example): 0 errors, host rule OK.
I mutation-tested the checker: with T1 = 90 it reports T1 errors, and with the DAV-false
row guarded on NRFD instead of NDAC it reports "DAV false before NDAC false".
I also ran `kit/run_handin.py` (no listeners there, so NRFD/NDAC float high) with the
fast and the plain core: identical traces, host rule OK, and my decoder accepts the
trace. The smallest gap from the last line change to DAV true is 111 clocks.

## Hard, missing or unclear in the manual; decisions

- **Negative logic** (3.5): `data` and `od` both send a 1 bit as a high line. There is no
  inverted data action, so each DIO line costs two rows (branch on `bit1`/`bit0`):
  16 rows for the byte. I didn't want to invert bytes on the host, because TASK.md forbids line coding.
- **Counts** (6, 7.2): a counter can only be loaded from its reload register, never from
  a FIFO byte, so lengths must go through COUNTER writes. The manual does not say how a
  host write to a reload register lines up with a running net. Here, `send()` first
  waits (free reads of MARK and D0_CFG) until the net is back in IDLE with an empty FIFO,
  so it cannot overwrite the reload values of a message that hasn't started yet.
  Messages are therefore sent one after another, with an idle gap of about 800 clocks
  (the host writes) between them.
- 9.1: the type of `symbols["counters"]` (a dict) is not documented; I handle both.
- Decided: DIO lines are not released between messages (they keep the last byte); TASK.md
  requires only DAV, EOI and ATN false when unused. The source does not check for "no
  listener" (NRFD and NDAC both false); with no listeners, DAV pulses for a few clocks.
- Decided: T1 = 110 clocks (10 % margin over 100), with NRFD tested after T1 so the
  listener's ready time overlaps with T1.
- Unsure: the hidden listener's exact behaviour. The net follows the lines only (no
  fixed delays), so any timing inside TASK.md's ranges should work.
