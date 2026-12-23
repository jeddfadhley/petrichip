# SPEC 1.5 features: sizes, predicted area, status (lane O, 23 Dec 2026)

Rules: SPEC.md 1.5. Model, assembler and tests: `sw/petri/`, `sw/tests/test_features.py`.
Presets `feat` and `feat-lean`: P 32, R 44, T 28 (lane G's default, notes/AREA.md 3), C 8, K 4,
FIFO depth 4, all four switches on. `feat-lean` is the one to harden (lean is G's recommendation).

## Predicted area (lane G's model, latch config, lean pins)

Base: G's measured default P32 R44 T28 C4 K2 D8, latch + lean, **586,221 um2 = 48.5%** of the
1.208 mm2 core. Increments are from lane L's IHP prototypes (notes/IDEAS.md) or arithmetic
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

For scale: G's budget is 41-46% of synthesised cells (section 2), and the default alone is 48.5%,
so features add 2.1 points to a design that already needs the LibreLane netlist fixes in
AREA.md 2. If the default does not route, the same features on G's **Safe** step (P32 R40 T24,
533,519 um2 measured) give about **559,000 um2 = 46.3%**.

## Decided for you (overnight rule: take the recommended option)

1. **Sizes**: feat on G's default P32 R44 T28, not SPEC's R48 T32 (coordinator, 23 Dec; R48 is G's
   "stretch" at 52.9% before features).
2. **FIFO depth 4** (IDEAS open point): WS2812 refill window 40 us instead of 80 us.
3. **FAULT_INFO names a place, pin or channel, not a row.** A row index needs per-row detection:
   R x P AND/OR for OVERFLOW (about 2,800 gates) and 2R x 16 for PINCLASH (about 1,400 gates),
   about 30k um2 (est., 1.2 points of the core, 15x IDEAS's 1.5k). Place / pin / channel come from
   vectors the chip already computes, about 2k. The row follows from the symbol table
   (rows producing into that place, acting on that pin, pushing that channel) and FIRED.
   Reversible: a first row-precise version was written (parked patch below) if the owner wants it.
4. **Bridge pairs fixed** (0-1, 2-3), no free partner index (saves 2 config bits per channel).
5. **Breakpoint "becomes marked" = a token is produced into it** (cheapest; a self-loop on a masked
   place breaks every firing). Host TOKEN_SET does not trigger it.
6. **Overrun is a FAULT_INFO kind** (not a STATUS fault, no halt).

## Status

- Done: SPEC.md 1.5, netfmt.md 9, model, assembler (`bridge`, `inc`, `breakpoint_writes`),
  disassembler, pncheck INC, JS parser (bridge/inc parse only), `nets/bridge_uart_spi.pn`,
  `sw/tests/test_features.py` (44 tests: one or more per feature; UART -> SPI through the bridge
  against a reference UART sender and SPI device, no host access; breakpoint run/STEP/resume;
  every SPEC net identical on spec/mid, feat and feat-lean while the features are unused).
- **RTL parked** (coordinator, 23 Dec): hw/src waits for lane P (naming, committed 3629b6a) and lane
  Q (latch config storage). A first Hardcaml version of all four features was written and cosim-checked
  before the stop: `cosim.py 200 cases small-feat` 0 mismatches, and four model mutations (INC +2, bridge
  off, overflow row, clash row) each caught (12-37 mismatching cases of 200); every existing preset's
  Verilog byte-identical. It used the row-precise FAULT_INFO (item 3 above), so it needs that block
  redone. Patch and new files: `~/xj-trees/lane-o-park/` (hw.patch, channel_br.ml, debug.ml,
  test_features.ml), outside the repo, to re-apply on top of lane Q.
- Not done: ci/configs/feat*, yosys area of the real RTL. Both follow the RTL.
