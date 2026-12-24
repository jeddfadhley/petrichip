# SPEC 1.5 features: sizes, predicted area, status (by an AI agent, 23 Dec 2026)

Rules: SPEC.md 1.5. Model, assembler and tests: `sw/petri/`, `sw/tests/test_features.py`.
Presets `feat` and `feat-lean`: P 32, R 44, T 28 (the default of notes/AREA.md 3), C 8, K 4,
FIFO depth 4, every switch on. `feat-lean` is the one to harden (notes/AREA.md recommends lean).

## Predicted area (the model of notes/AREA.md, latch config, lean pins)

Base: the measured default P32 R44 T28 C4 K2 D8, latch + lean, **586,221 um2 = 48.5%** of the
1.208 mm2 core. Increments are from the IHP prototypes (notes/IDEAS.md) or arithmetic
(marked est.). Not synthesised yet: the RTL is parked (below).

| Item | um2 | Source |
|---|---:|---|
| Base (default) | 586,221 | AREA.md, measured |
| 3 more index bits per row (C 8, K 4): 44 x 3 config latches x 30.84 | +4,100 | AREA.md latch cost |
| 4 channels at depth 4 instead of 2 at depth 8 | +2,500 | IDEAS 1 (28.5k vs 26.0k) |
| 4 more counters (4 x 1.45k) | +5,800 | IDEAS 1 |
| wider counter / channel selects | +2,500 | IDEAS 1 (est.) |
| channel bridge, 4 channels | +3,800 | IDEAS 2 (0.94k each) |
| breakpoint masks 32 + 44 bits, as flops, plus compare | +4,300 | IDEAS 4 (4.9k for 80 bits) |
| counter INC, 8 counters | +500 | IDEAS 5 |
| first-fault capture, place/pin/channel form | +2,000 | IDEAS 3 (1.5k) + priority encoders (est.) |
| **feat-lean total** | **611,700** | **50.6%** of the core |

For scale: the budget of notes/AREA.md is 41-46% of synthesised cells (section 2), and the default alone is 48.5%,
so features add 2.1 points to a design that already needs the LibreLane netlist fixes in
AREA.md 2. If the default does not route, the same features on its **Safe** step (P32 R40 T24,
533,519 um2 measured) give about **559,000 um2 = 46.3%**.

## Decided by the AI agents, under the owner's rule to take the recommended option

1. **Sizes**: feat on the AREA.md default P32 R44 T28, not SPEC's R48 T32 (chosen by the coordinating AI agent, 23 Dec; R48 is its
   "stretch" at 52.9% before features).
2. **FIFO depth 4** (IDEAS open point): WS2812 refill window 40 us instead of 80 us.
3. **FAULT_INFO names a place, pin or channel, not a row.** A row index needs per-row detection:
   R x P AND/OR for OVERFLOW (about 2,800 gates) and 2R x 16 for PINCLASH (about 1,400 gates),
   about 30k um2 (est., 1.2 points of the core, 15x IDEAS's 1.5k). Place / pin / channel come from
   vectors the chip already computes, about 2k. The row follows from the symbol table
   (rows producing into that place, acting on that pin, pushing that channel) and FIRED.
   Reversible: a row-precise version was written and cosim-checked first. It is not in this repository.
4. **Bridge pairs fixed** (0-1, 2-3), no free partner index (saves 2 config bits per channel).
5. **Breakpoint "becomes marked" = a token is produced into it** (cheapest; a self-loop on a masked
   place breaks every firing). Host TOKEN_SET does not trigger it.
6. **Overrun is a FAULT_INFO kind** (not a STATUS fault, no halt).

## Measured area (RTL, 23 Dec)

`sizing/synth_rtl.sh NAME` (yosys, IHP cmos5l typ, PDK latch map, hilomap; cell area before
placement repair, TT wrapper included), on the latch-config RTL. fit-* numbers from notes/FIT.md.

| Preset | P | R | T | C | K | D | features | flops | latches | cell area um2 | % of core |
|---|---|---|---|---|---|---|---|---|---|---:|---:|
| fit-default | 32 | 44 | 28 | 4 | 2 | 8 | none | 1,105 | 5,684 | 568,164 | 47.0 |
| **feat-lean** | 32 | 44 | 28 | 8 | 4 | 4 | all | 1,303 | 5,816 | **608,829** | **50.4** |
| feat (full pin and OVERFLOW rules) | 32 | 44 | 28 | 8 | 4 | 4 | all | 1,303 | 5,816 | 664,640 | 55.0 |
| fit-safe | 32 | 40 | 24 | 4 | 2 | 8 | none | 1,037 | 5,144 | 513,454 | 42.5 |
| **feat-safe** (lean) | 32 | 40 | 24 | 8 | 4 | 4 | all | 1,231 | 5,264 | 557,139 | 46.1 |
| fit-stretch (for scale) | 32 | 48 | 32 | 4 | 2 | 8 | none | 1,173 | 6,224 | 614,092 | 50.8 |

The features plus the C 8 / K 4 sizes cost **+40.7k um2 (+3.4 points)** over fit-default,
against the +25.5k predicted above from the prototypes. The prediction is too low by about 60%.
The base came in 18k under the AREA.md model (FIT.md: async reset), so the total (608.8k) is close to
the prediction (611.7k) for that reason only. In flops and latches: +198 flops (breakpoint
masks 76, 4 more counters and reloads 64, FAULT_INFO 16, FIFO and channel state), +132 config
latches (3 more index bits per row). The rest is logic: wider counter and channel selects in
every row, 2 more channels' guards and FIFO pointers, the bridge muxes. Flop-config runs
before the latch-config change gave the same picture (base R44 lean 767.1k, feat-lean 815.9k: +48.8k).
Without lean, feat is 55.0%: harden the lean one.

**Fit.** feat-lean is about the size of fit-stretch, which FIT.md puts just above the 0.50-0.55
mm2 routing budget. The AI agents also decided to build **feat-safe** (feat-lean on fit-safe's sizes
R40 T24) as the fallback: 557.1k um2, 46.1%, inside the budget. Suggested matrix: feat-lean and feat-safe next to the fit
presets; keep feat-lean only if fit-stretch routes.

## Status

- Done: SPEC.md 1.5, netfmt.md 9, model, assembler (`bridge`, `inc`, `breakpoint_writes`),
  disassembler, pncheck INC, JS parser (bridge/inc parse only; the JS model has no features),
  `nets/bridge_uart_spi.pn`, `sw/tests/test_features.py` (44 tests).
- RTL (on the latch config): `hw/src/channel_br.ml` (bridge channel),
  `hw/src/debug.ml` (FAULT_INFO, BP masks), `Step.Fc` and `Pins.Fc` (overflow places, clash pins),
  INC in the counter update. These are built only when a switch is on. Every existing preset's
  Verilog is byte-identical (checked on all ci/configs and src/).
- Tests: `hw/test/test_features.ml` (Cyclesim over SPI: register map, INC, bridge incl. full
  partner and LOAD-same-clock, FAULT_INFO kinds, sticky, clear, breakpoint on place and row,
  STEP, resume, TOKEN_SET), all ok. `cosim.py 500 small-feat` and `500 small-feat-lean`: 0
  mismatching cases each (about 100k clocks each; FAULT_INFO, breakpoint halts and overruns
  hit). Four model mutations (INC +2, bridge off, overflow and clash capture) were each caught
  (12 to 37 of 200 cases). `cosim.py --nets`: all 10 nets give identical traces on base,
  base-lean, feat and feat-lean, RTL and model (bridge_uart_spi on feat and feat-lean only).
- ci/configs/feat, feat-lean, feat-safe committed (feat-safe: RTL = model on bridge_uart_spi, four and i2c_ctrl, every column, 1,509 clocks each). Not yet in the gds-matrix default list.
- Not done: formal properties for the features (added later, notes/FORMAL.md), the JS viewer model.
