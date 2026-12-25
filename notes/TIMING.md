# Timing closure (by an AI agent, 23 Dec)

## 1. What the first routed layout showed

Run 51225904033, config fit-safe (P32 R40 T24, lean, latch config), CLOCK_PERIOD 20 (50 MHz). Route DRC, Magic DRC, LVS and antenna all clean, hold OK. Setup failed at the slow corner only.

| Corner (post-route STA) | Setup WNS | Path | Max frequency |
|---|---|---|---|
| nom_slow_1p08V_125C | -9.81 ns (TNS -3350, 407 endpoints) | 29.8 ns | 33.5 MHz |
| nom_typ_1p20V_25C | +1.20 ns | 18.8 ns | 53.2 MHz |
| nom_fast_1p32V_m40C | +7.59 ns | 12.4 ns | 80.6 MHz |

Also 205 max-slew violations (slow) and 39 max-cap violations (every corner). Pre-PnR STA on the synthesised netlist was -11.8 ns slow, with 9,052 slew violations.

**Worst path** (-9.81 ns): `chan0.tx_count` → `tx_empty` (NOR4, driving all 40 rows) → row enable (LOAD guard / data guard) → ready → **conflict chain** (prefix OR of lower ready rows, a linear NAND4/NOR4 chain of about 10 levels) → fire → **channel-op priority chain** (lowest firing row wins: about 20 alternating A21OI/O21AI levels) → `do_pop` / `do_push` → FIFO count and memory. That is about 32 logic cells plus 23 repair buffers.

The other violating endpoint groups follow the same pattern: counters (`count*`, through `cnt_zero` → counter guard and the counter-action priority chain), pins (`pin_out_q`, -6.2 ns, the 80-slot clash fold) and row ages (-5.4 ns). Start points: `chan*.tx_count` (220 endpoints) and `row*.age` (187).

**Diagnosis.** It is the step logic: enable → ready → lowest-wins resolution → actions. The SPI loader is not on any violating path. Neither are the pins' synchronisers or the config latches.

Two causes stack:

1. **Linear chains in the RTL.** Hardcaml's `reduce` and `List.fold` build left-fold chains, and SYNTH_STRATEGY "AREA 0" keeps them. These are the conflict prefix OR (40 deep), consumed/produced (40-deep OR), `Util.first_hit` (a 40- or 80-deep mux chain, used for counters, channels, pins and FAULT_INFO) and the PINCLASH fold.
2. **Repair too weak for routed wires at the slow corner.** The post-CTS resizer reached -0.31 ns on its own wire estimates. After routing the same netlist was -9.8 ns: weak cells (nand4_1, nor4_2) drove long wires with 1.9-4.5 ns slews. The resolved config had PNR_CORNERS unset, no LAYERS_RC, no MAX_TRANSITION, MAX_FANOUT 10, no post-GRT timing repair and no timing-driven placement. An earlier design on this PDK failed the same way: -1.99 ns on estimates, -6.78 ns routed.

## 2. Fix (semantics unchanged)

RTL (hw/src). Every change computes the same function with log depth instead of linear depth:

- `Util.first_hit`: a balanced tree. `(h1,p1)` before `(h2,p2)` gives `(h1|h2, h1 ? p1 : p2)`, so lowest index still wins. Used by counters, channels, full-rules pins and FAULT_INFO.
- `Step`: the lower-row claim OR is an exclusive Brent-Kung parallel prefix (`Util.prefix_or_excl`) over the per-row claim vectors `IN & ready`. That is the same value the linear accumulation gave, so a blocked row still blocks. Consumed and produced are OR trees. The full-rules two-producer check is one "at least two" tree (`Util.any_multi`). It flags exactly the places where two or more firing rows produce, which is what the OR of the old per-row `both` vectors gave.
- `Pins`: PINCLASH per pin is the "at least two acting slots" tree. The OR over pins is a tree.
- `Row.enabled`: the AND of the ten terms is a tree.

The probe names that formal and cosim use (`petrichip_step.ready`, `fire`, `row*.age`, `pin_out_q`) are unchanged.

LibreLane (src/config.json, shared by every ci config): a stronger repair recipe, which that earlier design also used. It sets PNR_CORNERS [nom_slow], LAYERS_RC (1.7-2.3x the tech LEF caps), MAX_TRANSITION 0.75, MAX_FANOUT 8, wire-length repeaters at 500 um, slew margin 30%, post-GRT design repair and timing repair, timing-driven placement, setup margin 1.0 / 0.5 ns, hold margin 0.20 / 0.10 ns (covers the fast corner) and TIMING_VIOLATION_CORNERS "*". CLOCK_PERIOD stays 20.

## 3. Pre-layout measurement (local)

There is no OpenSTA on the Mac, so the measurement is Yosys plus ABC `stime` with the IHP **slow** liberty (sg13cmos5l_stdcell_slow_1p08V_125C). The flow is the same as sizing/synth_rtl.sh (latch_map, dfflibmap). The "raw" column is after area mapping (map -B 0.9). The "sized" column is after `buffer -p; upsize; dnsize`, which stands in for the PnR repair. There is no wire load, so these figures measure logic depth only. The routed baseline came out at 2.3x the sized figure.

| Config | Raw path, before → after | Sized path, before → after | Cell area (um2), before → after |
|---|---|---|---|
| fit-safe | 20.2 → 14.0 ns | 13.0 → 8.0 ns | 549,261 → 564,471 (+2.8%) |
| fit-default | 20.6 → 15.0 ns | 12.8 → 8.1 ns | 605,881 → 623,878 (+3.0%) |

The critical path is now `count*` → `cnt_zero` → counter guard → ready → prefix → fire → counter-action tree → count. Before the change it began at `step_pending` / `adv` (fan-out 140, unbuffered) and ran through the same chains. The same 2.3x ratio would put the routed fit-safe path at about 18.5 ns, before the better repair settings are counted. So 50 MHz at the slow corner is plausible but not certain. Typical (53 MHz before) and fast already pass.

## 4. If 50 MHz still fails at the slow corner

- **(a) Lower the clock.** This changes only clock_hz and CLOCK_PERIOD; the RTL stays as it is. 33 MHz (30.3 ns) already passed on the old layout (path 29.8 ns, too little margin to sign off). 40 MHz (25 ns) should pass with this fix. 25 MHz is safe. Every engine time scales by 50/f, because one engine clock is one row-delay tick:
  - Pin-to-pin latency of 3 clocks becomes 75 ns at 40 MHz and 120 ns at 25 MHz.
  - Input pulses shorter than about one clock can be missed (20 → 25 → 40 ns).
  - Bit-time resolution coarsens. WS2812 (0.4/0.8 us ±150 ns) still fits at 25 MHz, with 40 ns steps.
  - The fastest controller SPI SCK (about clk/4) drops from 12.5 MHz to 10 or 6.25 MHz.
  - The host SPI limit of clk/8 drops from 6.25 MHz to 5 or 3.1 MHz, so a full load takes 2.8 or 4.4 ms.
  - UART up to 1 Mbaud and I2C at 400 kHz / 1 MHz are unaffected. Row DELAY values in nets/ must be recomputed for the new clock_hz; that is the assembler's job.
- **(b) Pipelined step.** Register the ready vector, so the engine evaluates enable/ready on one clock and resolves and fires on the next, with adv every second clock. This changes observable timing: a row fires on its (DELAY+1)th consecutive enabled *engine step*, and an engine step is 2 clocks. Pin sampling stays at the full clock, but pin-to-pin latency becomes 4-5 clocks. A one-clock pipeline that kept adv every clock would fire rows on a stale marking (double consumption), which breaks maximal-step semantics. So (b) amounts to a half-rate engine with a faster pin sampler: more RTL and a spec change for little gain over (a).

**Recommendation.** Run the layout with this commit at 50 MHz. If the slow corner still fails, prefer (a) at 40 MHz over (b). It is one config line, and SPEC 1.3 semantics stay exact in clocks.

## 5. Checks on this change

All pass:

- `dune test` (test_core, test_features).
- cosim, 0 mismatching cases in every run: small (300 cases), small-lean-latch (300), small-feat-lean (300), small-feat (300, full rules: the two-producer tree).
- cocotb (3/3, including test_row_program).
- `formal/run.sh small`.
- ci/regen.sh regenerated every ci/configs core. The Verilog is no longer byte-identical to before.

## 6. Synthesis undoes the prefix tree (23 Dec, later)

The balanced claim prefix of section 2 does not survive synthesis: area optimisation in ABC folds it back into a chain of about 14 NAND4/NOR3 gates, roughly half of the remaining worst path. Fix: a delay-aware ABC recipe, `src/abc_speed.abc` (two rounds of `&syn2; &if -g -K 6; &synch2; &nf`, no buffering), set with `SYNTH_ABC_STRATEGY_SCRIPT`. The RTL does not change.

Step block alone (fit-safe, slow liberty, no wire load), with the yosys 0.71 of LibreLane 3.1.0rc1:

| Recipe | Logic levels | Delay, unsized | Cell area (um2) |
|---|---|---|---|
| AREA 0 | 25 | 10.06 ns | 66,794 |
| abc_speed | 15 | 7.60 ns | 69,194 |

With local yosys 0.69 and `buffer -p; upsize; dnsize` after mapping: 6.72 ns -> 3.87 ns. Whole fit-safe chip, same method: 7.17 ns with abc_speed; the AREA 0 whole-chip figure is not measured yet. Whether this closes 50 MHz after routing is for the layout to show.

## 7. Layouts that meet 50 MHz with nominal wiring (24 and 25 Dec)

With our own maximum-wire models, built from PDK data, the shipped layout still meets 50 MHz, with 0.429 ns to spare, or 0.339 ns if the wire resistance is also taken at 125 °C. With every wire 10% worse than nominal it misses by 0.323 ns: [WIRE-CORNERS.md](WIRE-CORNERS.md).

An earlier layout of the same RTL, run 51513358370 in the table, missed 50 MHz with maximum wires by 0.049 ns, or by 0.122 ns with the resistance at 125 °C. For the shipped one we raised `PL_RESIZER_SETUP_SLACK_MARGIN` from 1 to 3 ns, and LibreLane went from 3.1.0rc1 to 3.1.0. The repair before routing now aims for more room, because routing makes these paths slower than that step expects.

The delay-aware recipe of section 6 was dropped: run 51314152391 needed 71% more wire than AREA 0 on fit-safe and could not be routed in 6 h (comment in `src/config.json`). With AREA 0 and the section 2 RTL and repair settings, CLOCK_PERIOD 20 (the first three from public repo commit 5decd5f):

| Config | Run | Setup slack, nom_slow_1p08V_125C | Cell utilisation | Antenna violations | DRC, LVS, precheck, gate-level test |
|---|---|---|---|---|---|
| fit-safe (40 rows) | 51422928787 | +0.655 ns | 53.9% | 1 | pass |
| fit-default (44 rows) | 51422946391 | +0.736 ns | 58.7% | 0 | pass |
| feat-safe (40 rows), without start-high | 51422966735, finished by 51486234932 | +0.534 ns | 58.0% | 0 | pass |
| feat-safe (40 rows), with start-high, setup margin 1 ns | 51513358370 | +0.194 ns | 58.7% | 0 | pass |
| **feat-safe (40 rows), shipped: with start-high, setup margin 3 ns** | 51771551868 | +0.617 ns | 58.7% | 0 | pass; see below for Magic |

The fit presets have 4 counters, 2 channels, FIFO depth 8 and none of the SPEC 1.5 features. feat-safe has 8 counters, 4 channels, FIFO depth 4 and the SPEC 1.5 features. GitHub's 6 h limit stopped the first run of the third layout after routing, in Magic DRC; `gds-resume.yaml` carried on from the saved files without routing again. On that layout four pins on two nets are over the 0.75 ns slew limit at the slow corner, by 0.13 ns at most.

LibreLane's own Magic DRC is now off in `src/config.json`, because it takes about an hour and only reads the layout. Tiny Tapeout's precheck runs the KLayout rules. We ran the Magic step apart on the finished GDS: 0 errors (`gates/logs/magic-drc.log`).

The timing run does not check the latches that hold the rows. `ci/latch_timing.py` does (notes/FORMAL.md, "Latch timing"). On the shipped layout all 5,264 pass at the three corners. At the slow corner the smallest margins are 14.0 ns (row address before the write pulse), 18.3 ns (pulse width) and 33.0 ns (data before the latch closes). Eight pins there are over the 0.75 ns slew limit, by 0.044 ns at most. The earlier layout had four, by 0.061 ns at most.

**Never write rows while the engine runs.** At the slow corner a newly written row bit takes up to 25.6 ns from the write pulse to a flop with maximum wires, and 24.9 ns with minimum wires ([latches.log](wire-corners/latches.log)). The clock is 20 ns, and `ci/latch_timing.py` only asks for 16 clocks.

Simulation of the shipped netlist with its delays, and a proof that it matches the RTL, are in [GATES.md](GATES.md).

## 8. Questions about timing (25 Dec)

All answers are for the shipped layout, run 51771551868. The timing figures come from OpenSTA on that run's own files ([results.log](wire-corners/results.log), [paths.log](wire-corners/paths.log)), and agree with the run's summary. Other paths start at the run folder, `runs/wokwi/`. These are calculated figures. No chip has been measured.

**What is the worst slack at each corner?** In ns:

| Corner | Setup | Hold | Recovery | Removal |
|---|---|---|---|---|
| nom_slow_1p08V_125C | 0.617 | 0.817 | 10.506 | 0.984 |
| nom_typ_1p20V_25C | 7.694 | 0.429 | 13.760 | 0.507 |
| nom_fast_1p32V_m40C | 11.318 | 0.197 | 15.783 | 0.243 |

The fast setup figure is a path from pad to pad (`ui_in[7]` to `uo_out[6]`). The worst flop-to-flop path there has 11.757 ns. These three corners, all with nominal wiring, are all that the layout run checked (`resolved.json:12`). The latches are outside this table: section 7 covers them.

**What margin is already inside those numbers?**

- Clock uncertainty 0.25 ns, for setup and hold alike (`final/sdc/tt_um_petrichip.sdc:10`).
- Derating 5% each way: early paths x0.95, late paths x1.05 (lines 100 and 101 of the same file, used at all three corners). It acts: in the worst setup path the same clock buffer, `clkbuf_0_clk`, counts as 0.259 ns on the launch side and 0.232 ns on the capture side. 0.076 ns is given back for the shared part of the clock path.
- Pads: 4 ns allowed outside the chip on each input and output.

So the 0.617 ns is what is left after 0.25 ns and the 5%. It is 3% of the clock period.

**Which violations stop the flow?** Setup and hold, at every corner: `TIMING_VIOLATION_CORNERS` is `*` (`resolved.json:554`), setup falls back to it (557), and hold is `*` (558). Both passed. Slew and capacitance do **not** stop it: their corner lists are empty (561 and 564), so a violation is only a warning. That is how the eight slew violations below got through. The fan-out limit has no checker; three buffers are over it, with 9 loads against 8.

**Which wiring corners were used?** The layout run used one, nominal. The wires were extracted once (`resolved.json:489`), and all three corners use that result. A later study timed the same layout with our own minimum, typical and maximum wire models, built from the PDK's process files. **With maximum wires, setup at the slow corner still passes, with 0.429 ns to spare. If the wire resistance is also taken at 125 °C, 0.339 ns is left. With every wire 10% worse than nominal, 21 flops miss, by 0.323 ns at most.** So the 0.617 ns covers our maximum-wire models, but not every spread the process spec allows. Hold, recovery and removal pass with all three wire models. Method and limits: [WIRE-CORNERS.md](WIRE-CORNERS.md).

**How far is the slew over the limit?** By 0.044 ns: `_60530_/A1` has 0.794 ns against 0.75 ns. Eight pins on two nets are over, all at the slow corner. The 0.13 ns in section 7 belongs to the layout without start-high, run 51422966735. Its reports are no longer at hand, so that figure was not checked again. The 0.75 ns limit is our setting; the slow library's own default is 2.51 ns.

**What is the mean time between failures of the input synchronisers?** We cannot give one. The usual formula is MTBF = e^(t/tau) / (T0 x clock rate x input edge rate). tau (how fast an undecided flop settles) and T0 (how wide its window is) are not in the library: its files have delays, setup, hold and pulse widths only. Getting them means a SPICE characterisation of `sg13cmos5l_dfrbpq_1`, which has not been done. The rate of input edges depends on the use.

What the layout does give is t. Each of the 17 synchronised inputs (16 pins, and the SPI select's own pair) goes through two ordinary `dfrbpq_1` flops, and the first drives only the second. At the slow corner the first flop has at least 17.42 ns of its 20 ns clock to settle, after its normal delay, the setup time, the uncertainty and the derating (`notes/fixed-circuits/sync_slack.tcl`, which also reproduces the 0.617 ns; its output is at the end of `wire-corners/paths.log`). As a sense of scale only, with assumed numbers: if T0 were 1 ns and all 17 inputs had 25 million edges a second, 1,000 years would need tau below about 0.43 ns.

One input has a second use that is not synchronised. `ui_in[7]` sets the start-high level during reset and reaches 14 flops directly. SPEC.md asks for it to be steady until 5 clocks after reset for this reason.
