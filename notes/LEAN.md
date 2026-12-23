# Lean variant: area against the full chip

The lean rules are in SPEC.md 1.3b. In short: a pin takes the OR of the 3-bit codes of every slot acting on it, not the lowest slot's action. PINCLASH is still detected. There is no two-producer OVERFLOW check; the kept-place OVERFLOW check stays. On every net pncheck accepts, lean and full behave the same.

## How measured

Yosys 0.69 generic `synth -top petrichip_core` with hierarchy kept, then `stat`, on `ci/configs/<name>/petrichip_core.v`. Counts are generic gates and flops, not IHP cells or µm². They are good for comparing designs, but not as a final area. Script: `build/lean/run.sh` (local, not committed); `generate.exe -config NAME` rebuilds the Verilog.

## Cells per block (whole instance count, including submodules)

| Block | spec | spec-lean | change | big | big-lean | change |
|---|---:|---:|---:|---:|---:|---:|
| petrichip_pins | 22,453 | 19,494 | -13.2% | 30,184 | 25,989 | -13.9% |
| petrichip_step | 15,215 | 12,237 | -19.6% | 40,697 | 33,882 | -16.7% |
| petrichip_regs | 6,795 | 6,795 | 0 | 13,793 | 13,793 | 0 |
| rows, timed (each) | 633 | 636 | | 897 | 897 | |
| rows, immediate (each) | 486 | 486 | | 748 | 748 | |
| channel (each) | 608 | 608 | | 608 | 608 | |
| core top-level glue | 3,492 | 3,471 | | 7,541 | 7,644 | |
| **Total cells** | **77,323** | **71,461** | **-7.6%** | **149,791** | **138,884** | **-7.3%** |
| **Flops** | 7,424 | 7,424 | 0 | 14,692 | 14,692 | 0 |

(spec has 32 timed and 16 immediate rows and 2 channels. big has 48 timed, 16 immediate and 4 channels. Per-instance blocks are the same in full and lean.)

## Reading

* Lean saves about 6k cells on spec and about 11k on big. That is about 16% of the pin and step logic together. The flops do not change, and they are most of the area in µm² (a flop is about 7 NAND2).
* Pins: the full rule muxes a 4-bit payload down a 2R-deep priority chain per pin. Lean ORs a 3-bit code. The OR tree is also log-depth instead of a 96-deep mux chain, which should help timing at 50 MHz more than the cell count shows. The 2-or-more PINCLASH detector and the per-slot pin decode are the same in both and are now most of the pin block.
* Step: lean removes the R x P two-producer check. The prefix-OR conflict logic, consume and produce stay.
* Behaviour: identical on accepted nets, so lean gives up only fault coverage on nets pncheck would reject. Those are a clash result that differs from "lowest row wins", and two producers into an empty place not being flagged.

## Tests

* `sw/tests/test_lean.py`: the lean rules (combine table, two producers not flagged, a kept place still flagged), presets, and every net in nets/ run in lockstep on the full and lean models (3 random pin seeds, original and shrunk delays), with equal StepResults and no faults.
* `python3 hw/test/cosim.py 200 1 small` and `... small-lean`: RTL vs model on random programs, with clashes and collisions. 0 mismatches each.
* `python3 hw/test/cosim.py --nets`: every net in nets/ (spec, or mid for 4 channels) gives 4 identical traces: full RTL, lean RTL, full model and lean model.
  Result: 9/9 nets, 1,509 clocks each, 4 identical traces, no faults.
* The nets cosim was the first run of the RTL driver with K > 1. It found a bug in the harness, not the chip: `cosim_rtl.ml` read the per-channel TX byte lists in reverse order (Base `List.init` evaluates from the last index). This is now fixed. The older small-build cosim (K = 1) could not see it.
