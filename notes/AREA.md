# PetriChip area (lane G, 23 Dec 2026)

Yosys synthesis against the IHP SG13CMOS5L typical Liberty (`sg13cmos5l_stdcell_typ_1p20V_25C.lib`,
IHP-Open-PDK `e73adb40`, the same PDK revision as Chronium's sign-off; SHA256 checked). Areas are
mapped cell area **before** placement repair buffers. The 8x4 core is 1718.4 x 703.1 um = **1.208 mm2**
(die 1724.16 x 710.64 minus Tiny Tapeout margins).

Files: `sizing/proto.v` (parameterised prototype of SPEC section 1), `sizing/synth.sh P R T C K D LATCH PA_OR`,
`sizing/synth_rtl.sh <ci config>` (the generated Hardcaml core, same flow), `sizing/summarize.py`
(table and fit). Everything below is reproducible from those.

## 1. Results

| P | R | T | C | K | config storage | pin rule | flops | latches | cell area um2 | % of core |
|---|---|---|---|---|---|---|---|---|---|---|
| 32 | 48 | 32 | 4 | 2 | flop | priority (SPEC) | 7,441 | 0 | 884,699 | 73.2 |
| 32 | 48 | 32 | 4 | 2 | latch | priority | 1,585 | 6,272 | 680,384 | 56.3 |
| 32 | 48 | 32 | 4 | 2 | latch | lean (OR) | 1,585 | 6,272 | 639,523 | 52.9 |
| 48 | 48 | 32 | 4 | 2 | latch | lean | | 7,904 | 768,299 | 63.6 |
| 32 | 44 | 28 | 4 | 2 | latch | lean | | 5,728 | 586,221 | 48.5 |
| 32 | 40 | 24 | 4 | 2 | latch | lean | | 5,184 | 533,519 | 44.2 |
| 24 | 40 | 24 | 4 | 2 | latch | lean | | 4,544 | 481,602 | 39.9 |
| 32 | 32 | 24 | 4 | 2 | latch | lean | 1,303 | 4,224 | 447,697 | 37.1 |
| 48 | 64 | 32 | 8 | 4 | latch | priority | 2,225 | 10,624 | 1,105,343 | 91.5 |
| **real RTL** `ci/configs/spec` | | | | | flop | priority | 7,367 | 0 | **887,686** | 73.5 |
| **real RTL** `ci/configs/spec-lean` | | | | | flop | lean | 7,367 | 0 | **833,607** | 69.0 |

The prototype predicts the generated Hardcaml core to within 0.3% (884.7k vs 887.7k um2 at
the SPEC sizes), so the model below can be trusted for the real RTL.

The (64,64,48), (64,96,64) and larger runs from the brief were stopped for speed; the model
puts them at 99% and 144% of the core even with latch config, so they cannot fit.

**Fit** (latch config, lean pins, C 4, K 2; within 0.1% on all five fitted points; the sixth, P32 R44 T28, came in 0.1% under):

    area_um2 = 30.84 * cfg_bits + 101.9 * P * R + 3,793 * R + 1,987 * T + 44,000
    cfg_bits = T * (NB0 + 16) + (R - T) * NB0,   NB0 = 2P + 2(log2 P + 2) + 40   (120 at P = 32)
    flop config instead of latches: + 36.3 um2 per config bit (dfrbpq + hold mux - dlhq)

So at P = 32 a row costs about 10.8k um2 (half of it its 120 config bits), a timed row
2.5k more, and a place 7.8k at R = 48. C = 8 / K = 4 instead of 4 / 2 adds roughly 4%.

## 2. What routes

There is no PetriChip place-and-route result yet. The local LibreLane trial (Docker, LibreLane
3.1.0rc1 image, PDK fetched by ciel into `~/.volare/ciel`) ran through synthesis and was stopped
on the coordinator's instruction in favour of the CI matrix (gds-matrix on the public repo). The
first matrix run was cancelled before placement; the lean-variant run (51216238778) failed placement
(below); its `spec` job was still running when this was written. Nothing was missing locally: the flow works on this Mac when needed.

The budget is therefore taken from Chronium's hardened layouts in this same 8x4 core:

- v3: 476k um2 of synthesised cells routed, but only just (Metal3 85%, 5 h 22 min of detailed routing).
- v4: 0.46 mm2 placed (38%) routed cleanly in 2 h 25 min.
- v5 lock: standard cells at 53% of the area the macros leave (61.4% with macros); placement density 60 and 65 did not route. Repair buffers were 30% of cell area there (66 MHz, hold); at 50 MHz expect 10-20%.

**Budget: about 0.50-0.55 mm2 of synthesised cells (41-46% of the core), which places at roughly
55-62%.** Config latches have little wiring per cell, which helps; the IN/OUT matrix and the pin
action fan-in do not.

**Consequence: every flop-config build is out**, including the SPEC sizes (73%). The real RTL as
generated today would not route. Latch-based config (SPEC fallback 3) is not a fallback but the
first lever: it saves 36 um2 per bit, 228k um2 at the SPEC sizes.

### First CI result: spec-lean does not place (run 51216238778, job gds (spec-lean))

LibreLane's synthesis of the same `spec-lean` core gave **1,650,020 um2** (122,731 cells) and global
placement stopped at once: `GPL-0301 Utilization 137.773% exceeds` (region 1,208,173 um2). Against the
833,607 um2 of the plain flow above, the extra is:

| Item | um2 | Cause (to check in the RTL/CI lanes) |
|---|---|---|
| buf_1 37,029 + buf_2/4/8/16 19,488 | ~554,000 | LibreLane's INSBUF pass and synthesis buffering; 37k `buf_1` looks like wires the generated Verilog connects directly (assign chains / kept names) |
| tiehi 7,367 | 53,500 | one tie cell per flop for the unused RESET_B pin (exactly the flop count) |
| I/O pad cells in the stat | 115,200 | stat artefact of the TT wrapper; not placed |
| mapping difference | ~94,000 | 7,088 mux2 vs 2,046 locally |

So the budget in section 2 applies to the plain-synthesis area *and* requires the LibreLane netlist to
come out within about 10% of it: the buf_1 flood and the per-flop tiehi have to go first (latch
config removes most of the tiehi, since dlhq has no reset pin). Without that fix nothing below fits.

## 3. Recommendation

1. **Config in latches** (dlhq, 30.8 um2), written a word at a time with a glitch-free enable (Chronium's
   `pe_ram` scheme). Hardcaml has no latch primitive: instantiate a small hand-written Verilog latch
   module (or the cell) as a black box from the generated code.
2. **Lean pin rule** (SPEC 1.3b, already in the RTL as `lean`): saves 6% (41k um2) at the SPEC sizes.
3. **Default: P 32, R 44, T 28, C 4, K 2, D 8** - 586k um2 measured (48.5%; model 587k). Uses the area; one step under
   the SPEC sizes. Harden it first.

Ladder (all latch config, lean pins; model numbers, measured where marked):

| Step | P | R | T | cell area um2 | % core | Note |
|---|---|---|---|---|---|---|
| Stretch | 32 | 48 | 32 | 639,523 (measured) | 52.9 | SPEC sizes; only if the default routes with margin |
| **Default** | 32 | 44 | 28 | 586,221 (measured) | 48.5 | |
| Safe | 32 | 40 | 24 | 533,519 (measured) | 44.2 | worked nets in SPEC 2 still fit (32 rows, 22 timed) |
| Floor | 32 | 32 | 24 | 447,697 (measured) | 37.1 | fits the four-protocol image exactly |
| Flop config only | 32 | 32 | 24 | ~601,000 | 49.8 | largest flop build; if latches are refused |

Suggested CI matrix: Stretch, Default and Safe in parallel, latch + lean, placement density 60.
Keep the largest one that finishes detailed routing with zero violations and closes 50 MHz.

## 4. Smaller savings not yet taken

- Per-word latch enables are one flop each here (432 flops, ~21k um2); a row one-hot plus word one-hot
  needs about 60.
- With flops, a clock gate per 16-bit word (lgcp, 27 um2) instead of a hold mux per bit saves 16 um2/bit.
- `row_readback` must stay off: the readback mux is not in these numbers.
- Hold repair on the config write path is not in these numbers; check it on the first harden.
