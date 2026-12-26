# Head to head with the microcontroller on the board

24 December 2026, corrected the same day after a review, and on 25 December for
job 2: an earlier version said that this chip cannot do it. The plan and the
predictions, `HEAD-TO-HEAD-PLAN.md`, were committed first and are unchanged.
Code and tests: `notes/head-to-head/`. All of it is simulation. The commits that
show this order are in the development history, not in this repository.
The question at the top of the plan came from an AI agent that we asked to
question the chip as a judge would. "The judge" in the plan's rule 4 means that.

**Answer: we found no protocol job this chip does that the RP2350 cannot.** Of
seven tests the RP2350 wins six, one is a tie, and the chip wins none. With
nets written after the first result, the chip can do all seven jobs. The frame with a
CRC takes all four of its channels.

**M** measured in simulation, **D** from the datasheet or by counting, **E**
estimated. Chip at 50 MHz, RP2350 at 150 MHz. "Share" is the largest part used
of any one resource (D). SM = state machine; the RP2350 has 12, and 2 cores.

"Nothing in Raspberry Pi's tools" means pioasm and the SDK. Outside tools for PIO
check some timing or a set number of clocks. We ran none of them.

| Job | Works? (M) | Share: chip / RP2350 | Worst reaction: chip / RP2350 | On a clash | Checked before running | Size: chip / RP2350 | Winner |
|---|---|---|---|---|---|---|---|
| 1 UART sender | both | 25% (1 channel) / 8% (1 SM) | none needed | one writer | pncheck / nothing in Raspberry Pi's tools | 4 rows / 4 instr. | **RP2350** |
| 2 Frame with CRC-16 | both; RP2350 without a core | 100% (4 channels) / 19% (3 of 16 DMA channels, E) | none needed | one writer | pncheck, 43,340 states / nothing in Raspberry Pi's tools | 30 rows / 4 instr. | **RP2350** |
| 3a Watchdog, 12 lines, 1 us | both | 100% (24 timed rows) / 50% (6 SMs and 1 core) | 80 to 100 ns / 954 ns late (M) | chip: a token picks one. PIO: all set the pin high | pncheck, 8,191 states in 311 s / nothing in Raspberry Pi's tools | 36 rows / 11 instr. in 2 blocks, and a core loop | **RP2350**, by 46 ns |
| 3b The same, 100 ns | both | 100% / 100% (12 SMs) | 80 to 100 ns / 73 ns late (M) | as 3a | as 3a | 36 rows / 11 instr. in 3 blocks | **tie** |
| 4 Two senders, one wire | both | 50% (2 channels) / 17% (2 SMs) | a byte waits 19.98 / 19.88 bit times (M) | cannot happen: token / flag hand-over | pncheck, 22 states, no timing / our own search, 139,325 states, with timing | 10 rows / 10 instr. | **RP2350** |
| 5 I2C referee and a UART sender | both | 100% (40 of 40 rows) / 50% (1 core), 3 SMs | 80 to 100 ns / 313 to 320 ns; without a core 47 to 53 ns (M) | separate pins | pncheck, 14,080 states / nothing in Raspberry Pi's tools | 40 rows / 17 instr. and C | **RP2350** |
| 6 GPIB, three listeners | both | 34% (11 places) / 8% (1 SM) | ready to DAV 200 ns / 27 ns; a byte 461 / 280 ns (M) | one writer | pncheck on a bus net, 56 states / our own search, 1,985 states | 11 rows / 8 instr. | **RP2350** |

## Changed after review

A second AI agent reviewed the first version. We ran its
scripts again and checked its hardware claims against the datasheet.

| Job | First verdict | Verdict now | Why |
|---|---|---|---|
| 3a | tie, both 100% full | RP2350, at 50% | the core reads latched edges, so it sees every pulse and can serve 6 lines (`watch6i.s`) |
| 5 | RP2350; "chip no, 42 rows, 40 exist" | RP2350 by share; the chip can do it | the referee fits in 36 rows (`i2c_referee_36.pn`), 40 with the UART |
| 5, reaction | RP2350 353 ns, with a core | 313 to 320 ns; 47 to 53 ns without one | PIO registers take 2 cycles to read, not 4; two SMs can replace the core |
| Tally | RP2350 5, ties 2, chip 0 | RP2350 6, tie 1, chip 0 | |
| 2, on 25 December | RP2350; "chip no". "One job, the frame with a CRC, this chip cannot do at all." | RP2350 by share; the chip can do it | a program from the blind round made a CRC-16 for USB in its net alone (`uart_crc_frame.pn`) |

**The 36-row net, the core loop with six SMs, and the referee without a core
were all written after the plan and after the first result.** The plan had fixed
the nets "as they are in `nets/`". Under that wording the chip still misses job 5.

**Job 2 was our mistake: we wrote "cannot" without an attempt.** The plan said "the chip has no sum
or XOR", and we took that for an answer. In our blind round, AI agents wrote programs
for protocols from the manual alone. One of them sends USB packets, and the net
makes their CRC-16, not the host. It keeps the CRC register in two channels and the
feedback bit on a pin, where a toggle is an XOR. We used that idea for `uart_crc_frame.pn`,
written after the plan and after the first result. The plan named no net for job 2.
The winner and the tally stay the same.

## What to know when reading it

- **Job 2 fills the channels.** The net has 30 of 40 rows (11 of 24 timed), 20 of 32 places,
  6 of 8 counters and 4 of 4 channels. Pins 0, 1 and 2 carry CRC bits, so their pads must
  stay open. No second UART sender fits. A 1-Wire reset does (36 rows).
- **Job 2 is the same CRC on both sides**: polynomial 0x1021, start 0xFFFF, not reflected,
  high byte first, as in `job12.py`. 467 frames at 1 Mbaud or faster were right, 208 of
  them random (M). On the shipped Verilog, 11 frames equal the model on all 198,682 clocks.
  With one word changed the net makes the reflected CRC. That is another CRC, not this job.
- **Job 2 has a top speed on the chip.** A CRC byte takes 257 clocks to compute, so bytes
  follow each other without a pause up to 1.92 Mbaud (26 clocks a bit). Above that the
  bytes stay right, with pauses between them. The net reads its own pins back after 3
  clocks. With two more clocks for slow pads the limit is 1.25 Mbaud. No pad has been measured.
- **Job 3a is won by a thin margin.** The constructed worst case is 954 ns of the
  1,000 allowed. It is 993 ns if each bus access costs one cycle more, and 1,033 ns, a
  miss, if two more. At 133 MHz it is 1,075 ns. The cycle counts are for a
  Cortex-M0+; the RP2350 has M33 cores. Half an RP2350 reaches its limit at about 1 us.
- **3b depends on the number we chose.** The chip's own bound is 100 ns. From 74
  to 99 ns only the RP2350 passes.
- **The older board.** An RP2040 has 8 SMs, so in 3b two lines go to each core: up
  to 218 ns late at 200 MHz (M). The chip wins 3b against it. 3a done that way fills
  both machines, a tie. We did not size the other jobs for it.
- **Job 5 without a core** takes 4 SMs and 56 instructions, 58% of the program
  store, so the version with a core has the smaller share. After a fault the host
  must restart two SMs. The chip's net finds the next STOP alone.
- **ALARM in 3b** leaves the RP2350 on three pads, one a block, to be joined outside or
  by a core. The chip has one pad.
- **The chip needs a host in every job**, and the host is this microcontroller.
- **The checker.** We know of none in pioasm or the SDK. For jobs 4 and 6 we wrote
  a search in 49 lines, plus the property for each job. It also proves the longest wait,
  which pncheck cannot. The first published pncheck (commit d4ece4a) could
  wrongly pass a net (`pncheck_false_pass.py`). The pncheck here has the fix, and gives
  the same verdicts on the nets here.

## Predictions

Right winners: all seven. Wrong reasons: in 2 the chip can make the CRC. In 3a one
core cannot serve 12 lines (3.7 us late); it takes six SMs as well. In 5 the chip does
fit, with a smaller net.

## What the write-up may say

> In simulation, the microcontroller on the board did every job we compared,
> usually with less of itself. What this chip offers is a different way to
> write the job: every rule is tested on every clock, and a checker searches the states a net can reach for
> rules that clash before you load it, which is a check with stated limits
> and not a proof.

This holds for the fixed checker, the one in this repository.

## Limits, weakest first

1. **AI agents wrote both sides, the PIO model and the review.** No PIO expert has seen
   it. The model matches published machine code and example programs, and the
   reviewer's 29 tests from datasheet chapter 11. It was not compared with another
   emulator or with hardware.
2. 3a turns on a few cycles of an M0+ model and on how we read the timing of the edge
   latches. DMA latency is not modelled.
3. "Cannot" and "no way under 12 SMs" in 3b mean that we found no way. In job 2 we wrote
   "cannot" about the chip, and it was wrong.
4. Reactions in jobs 4 to 6 are the worst seen. For PIO in job 4, 159 cycles (19.88 bits)
   is also the proven worst, with queues 2 deep.
5. Job 6 used 160 ns of settling. With open-drain drivers IEEE 488.1 asks for 2 us, and
   the net in `nets/demos/` now waits that long. `job6.py` rebuilds the version measured.
   The wait is the same for both sides.
6. `watch12.pn` ran on the RTL for 19,531 clocks. The 36-row referee ran there too,
   alone and with the UART. That test bench is not in this repository. It equals the 38-row net by test, not by proof.

Sources: RP2350 datasheet (2.1, 9.5, 11, 12.6), RP2040 datasheet,
raspberrypi/pico-examples, pico-sdk release 2.1.1 (RP2040 at 200 MHz), and the
Tiny Tapeout ETR board guide, which names an RP2350B.
