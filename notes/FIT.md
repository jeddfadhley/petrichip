# PetriChip fit (lane Q, 23 Dec 2026)

Goal: get the core to place and route in the 8x4 core (1.208 mm2). Lane G found the problems
(notes/AREA.md); this note covers the fixes and the fit presets.

## 1. Why the spec-lean harden reached 138% (run 51216238778)

| Cause | Evidence | Fix |
|---|---|---|
| ~56,500 buffers (554k um2) | LibreLane's default `SYNTH_STRATEGY` is `DELAY 4` (`06-yosys-synthesis/DELAY_4.abc`), and ABC buffers every high-fanout net for delay. An earlier design on this PDK had the same problem (~4,000 extra buffers), and `AREA 0` fixed it. | `src/config.json`: `"SYNTH_STRATEGY": "AREA 0"` |
| 7,367 tiehi (53.5k um2) | The IHP cmos5l library has **only reset flops** (`dfrbpq`, `dfrbp`; no plain DFF). A flop with no reset net gets RESET_B tied to 1, and LibreLane's `hilomap` (no `-singleton`) makes one tie cell per constant pin. The RTL used a *synchronous* clear for state and no reset for config, so all 7,367 flops got a tie. | State flops: async reset from the synchronised rst_n (commit 0c04c763). Config: latches (`dlhq` has no reset pin). Now **1 tiehi** in the whole chip. |
| flop config (36 um2/bit more than a latch) | AREA.md | Latch config (`Config.latch_cfg`, commit 03af5cc7) |
| 8 IOPad cells in the stat | listed under ABC's output in the DELAY run | expected to go with AREA 0 (to check in the trial, section 4) |

## 2. Latch config

- `hw/src/cfg_latch.ml`: each 16-bit config word (8 per row at P = 32, plus the DELAY) is an instance of
  the hand-written module `petrichip_cfg_latch` (W latches in an `always @(G or D) if (G) Q = D;` with
  `verilator lint_off LATCH`). The PDK's `latch_map.v` maps it to `sg13cmos5l_dlhq_1`.
  `generate.exe` appends the module to a latch build, so each `ci/configs/*/petrichip_core.v` is still one
  file. LibreLane lint in the local trial: 0 errors, `design__inferred_latch__count` 0.
- Write path (`regs.ml`): a ROW_DATA write captures the data, target row and target word into flops; one clock
  later `cfg_pulse` is high for one clock. Word enable = `pulse & row_hit & word_hit`. The decode
  inputs settle a clock before the pulse and only the pulse moves while it is high, so the enables are
  glitch-free. D does not change for at least 16 SPI clocks around the pulse. The engine only reads.
- STA: the latch enables come from logic, not from the clock, so the latches are unclocked config.
  Their outputs are static while the net runs, so no setup or hold repair goes onto config paths.
- Simulation: Cyclesim uses a flop with enable G (`Cfg_latch.model`, set by `hw/tb`). The two hold the
  same word because the pulse lasts one clock and D is stable around it.
  - `make hwtest`: all tests on `small` and `small-latch`.
  - cosim (model vs RTL), 300 random cases each: small, small-lean, small-latch, small-lean-latch, 0 mismatches.
  - cocotb `test_row_program` (iverilog; loads every row over SPI, then runs a two-row net) passes on
    spec, fit-stretch and fit-default (`PETRI_ROWS=44`). With the latch disabled it fails, so the test
    really exercises the latches.

## 3. Fit presets (all lean pins + latch config, C 4, K 2, D 8)

Local yosys with the IHP typ Liberty, PDK latch map and hilomap (`sizing/synth_rtl.sh NAME`). This is cell area
before placement repair buffers.

| Preset | P | R | T | flops | latches | tiehi | cell area um2 | % of core | G's model (AREA.md) |
|---|---|---|---|---|---|---|---|---|---|
| fit-stretch | 32 | 48 | 32 | 1,173 | 6,224 | 1 | 614,092 | 50.8 | 639,523 (52.9) |
| **fit-default** | 32 | 44 | 28 | 1,105 | 5,684 | 1 | **568,164** | **47.0** | 586,221 (48.5) |
| fit-safe | 32 | 40 | 24 | 1,037 | 5,144 | 1 | 513,454 | 42.5 | 533,519 (44.2) |
| spec-lean (flops, after the reset fix) | 32 | 48 | 32 | 7,367 | 0 | 6,225 | 876,823 | 72.6 | |

The fit presets come in 3-4% under G's model, mainly because the async reset removes the clear gating
from every state flop and the write scheme has no enable flop per word.
fit-default and fit-safe sit inside G's 0.50-0.55 mm2 routing budget. fit-stretch is just above it.

Fan-out: the config bits each drive only their own row, so they are not a fan-out problem. The
wide nets are the marking bits (each feeds every row's IN mask and test muxes), the pin levels
(every row's pin-guard muxes) and `cfg_wdata` (all ~380 latch words). The resizer buffers these
(PDK `MAX_FANOUT_CONSTRAINT` 10). No RTL duplication for now: duplicate only if the trial or CI
shows those nets in the timing or congestion reports.

## 4. Local LibreLane trial (fit-default, Docker, LibreLane 3.1.0rc1, to GPL)

`sizing/runs/pnr/projq/run_trial.sh` (PDK_ROOT=~/.volare, ciel layout). Lint step passed: 0 errors,
0 inferred-latch errors with the latch module. Then the synthesis ABC pass (AREA 0) ran for 33 minutes
at 100% of one core in Docker and did not finish, so it was stopped. CI runners got
spec-lean through synthesis in about 20 minutes, so CI is the quicker place to check placement.
The section 3 numbers come from the same Liberty and latch map, so the CI synthesis area should be
close to them unless repair adds a lot.

## 5. CI

Run gds-matrix with `["fit-default","fit-stretch","fit-safe"]`. `src/config.json` (AREA 0, the
GRT layer adjustments, density 60) applies to all of them. Keep the largest one that routes with
zero DRC and closes 50 MHz. If GPL reports GPL-0302, raise density to 65. If global routing
overflows, lower it to 55 first.
