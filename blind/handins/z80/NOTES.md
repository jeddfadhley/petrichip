# Z80 bus generator on PetriChip (feat-safe): notes

## Claimed grade: **pass**

The net makes all the signalling: the free-running CLK, every strobe edge,
the I/O wait state, the M1 refresh pulse, and putting each byte on D0-D7.
The host does no protocol work. For each machine cycle it pushes two words:
the data byte, as given, into D0_FIFO, and the cycle's kind as a 3-bit code
into D1_FIFO (M1=1, MR=6, MW=2, IR=4, IW=0, read lsb first:
bit0 = M1; otherwise bit1 = memory/I-O, bit2 = read/write). The code is just the
message's kind field (the "3 bits of kind" that the payload count includes)
written as a number. It is a fixed lookup, not a computation. Words per
message are 2 × cycles, at most 12 for 6 cycles, against a limit of
ceil(66/8)+4 = 13. finish() writes nothing.

## Resources (feat-safe: 32 places, 40 rows, 24 timed)

- Places: 26 (CK; KI K0 K1; A1-A6; MEM1-MEM3; IO1-IO3; DIDLE DL GO S1-S7)
- Rows: 32. Delayed rows: 2 (`CK -> CK after H-1`, the clock;
  `IO2 -> IO3 after 4H-2`, which skips over the I/O wait state).
- Counters: 0. Channels: 2 (DB = 0, the data byte, lsb; KC = 1, the kind code, lsb).
- Pins: /M1 0, /MREQ 1, /IORQ 2, /RD 3, /WR 4, CLK 5, D0 7, D1-D7 8-14,
  all push-pull. Pin 6 is not used. Pins 8-14 start low (no `reset(start_high)`).

## How it works

- **Clock:** `CK -> CK after 6 do CLK toggle`, so 7 clocks high and 7 low:
  a 280 ns period (≥250), with 140 ns high and 140 ns low (≥110). It runs
  from load to the end. Between cycles the T-states are idle, with all strobes high.
- **Sequencer:** this part is driven by edges. Its rows read CLK back
  through the uio pad with `CLK rise` / `CLK fall` guards, so every strobe moves
  exactly 3 clocks (60 ns) after its clock edge (manual 4, rule 7). The one
  exception is /M1 at the end of M1, which moves a clock later (80 ns), after
  /MREQ and /RD. Edges with no strobe change are counted by "skip" rows. The I/O
  path skips with one delayed row instead.
- **Dispatch:** `KI -> K0 do load KC`, then rows that branch on KC's end bit
  and shift. The start rows fire on the T1 rise. The kind byte stays in
  KC's shift register for the whole cycle, so the memory and I/O paths share
  their places and choose RD or WR by the end bit (`KC bit1/bit0`).
- **Data bus:** `DIDLE -> DL do load DB` loads the next byte early. Each start row
  consumes DL and makes GO. Then 8 rows (`PIN data DB, shift DB`) put bit 0 to
  bit 7 on D0 to D7, one per clock. This happens 4 to 11 clocks after the T1 rise,
  so data never changes before the previous cycle has ended. Each byte
  is on the bus well before the earliest sample time: the M1 T3 rise minus 35 ns, or
  the MW T1 fall plus 150 ns (which comes at T1 rise plus 14.5 clocks).
- Timing per cycle, where R is the T1 rise in chip clocks:
  M1: /M1↓ R+3, /MREQ,/RD↓ R+10, /MREQ,/RD↑ R+31, /M1↑ R+32,
  /MREQ↓ R+38, /MREQ↑ R+52. MR: ↓ R+10, ↑ R+38. MW: /MREQ↓ R+10, /WR↓ R+24,
  both ↑ R+38. IR/IW: /IORQ and /RD or /WR ↓ R+17, ↑ R+52.

## pncheck (check_text, feat-safe)

    states 150, dead markings 0, pin waits 0
    PASS 1-safety, pin-driver exclusion, counter-action exclusion,
         channel-action exclusion, deadlock freedom,
         home-state reachability (home {CK KI DIDLE})

## How I checked the waveform

`check_z80.py` (in this folder) does the following:
1. It makes random instruction-like messages, 1-6 cycles each, with all five kinds
   and a final `[["M1",0]]`.
2. It runs `kit/run_handin.py --trace`.
3. It decodes the trace from TASK.md's rules. It finds the CLK edges and ties each
   strobe change to the latest edge. It recognises each cycle by its first
   strobe, and requires the exact set of strobe moves on the exact T-state edges
   (nothing extra).
4. It checks every limit in TASK.md: the CLK period, high and low times; the
   delay of each strobe after its edge; the /MREQ low and high widths; the /WR
   width; /M1 not rising before /MREQ and /RD; read data stable around its
   sample point until /RD rises; write data stable from T1 fall + 150 ns until
   the next rise; strobes high at clock 0.
5. It compares the decoded [kind, byte] list with the messages.

Results:
- 300 messages (1004 cycles): no errors, host rule OK. Seeds 1-5 and a lone NOP
  also passed.
- The checker caught four deliberate mutations: H=6 (240 ns period), /M1
  rising with /MREQ, a short I/O wait, and a data bit on the wrong pin.
- `--core plain` (model.py) gave a trace identical, byte for byte, to the default C core.

## What was hard or unclear in the manual

- **§5.1 and §4 rule 7:** it took some thought to see that the clean way to
  follow my own clock is to read the CLK pin back on its uio pad. Rule 7
  ("guard true at edge k+3") gave the 60 ns latency exactly. The
  manual gives no worked example of a net following its own output, which would have helped.
- **§3.5 and §8.3:** the manual does not say outright that one row may have both a
  data guard and a data action on the same channel (`when KC bit1 ... do shift
  KC`). I read "one channel field" as allowing it, and the assembler accepted it.
- **§8.6:** immediate rows past the 16th spill into timed slots. My net has 30
  undelayed rows, but no two rows that share an IN place can be ready together
  (their guards exclude each other), so priority does not matter.
- **Not in the manual:** how 8 parallel output pins can be set from a channel.
  I put one `data` + `shift` row per pin. That takes 8 rows, 8 places and 8 clocks.
- **Unsure decisions:**
  - **Kind code:** passing the kind as a small code byte counts as "the
    message's fields as given". It is a direct encoding of the kind field.
  - **Data bus:** the data bus keeps its last value between cycles and is
    driven by the chip even in read cycles. TASK.md says the trace shows
    the bytes memory returns, and there is no other device.
  - **/M1 at the end of M1:** /M1 alone stays low for one 20 ns clock after
    /MREQ and /RD rise. TASK.md asks for exactly that order.
  - **Strobe latency:** strobes change 60 ns after their edge, rather than at the
    same clock as the edge, so they are clearly "after" it.
  - **Gaps between cycles:** they are idle T-states, set by host speed
    (about 200 clocks per host word). TASK.md allows any whole number of them.
