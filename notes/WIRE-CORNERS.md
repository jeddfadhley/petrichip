# Wiring corners (25 Dec)

**Does the shipped layout meet 50 MHz when the wires are worse than nominal? With our maximum-wire models, yes. With every wire 10% worse, no.** The maximum-wire models are our own, built from PDK data. With them, setup at the slow corner passes with 0.429 ns to spare. If the wire resistance is also taken at 125 °C, 0.339 ns is left. With all wires 5% worse than nominal it passes by 0.176 ns. With all wires 10% worse it fails by 0.323 ns (see the scaling study). Hold, recovery, removal and the row latches pass with the minimum, typical and maximum models.

An earlier layout of the same RTL (run 51513358370, netlist d3e2a218) missed 50 MHz with maximum wires by 0.049 ns, or by 0.122 ns with the resistance at 125 °C. We changed one design setting and laid the chip out again: `PL_RESIZER_SETUP_SLACK_MARGIN` went from 1 to 3 ns, so the repair step before routing leaves more room. The LibreLane version also went from 3.1.0rc1 to 3.1.0. The RTL did not change.

These are calculated figures for run 51771551868 (netlist 12e4f2cd). The layout was made with LibreLane 3.1.0. OpenSTA and OpenROAD here come from the image of 3.1.0rc1. They give the run's own 0.6170 and 0.1968 ns again, and extracting again with the shipped rules gives the shipped SPEF, line for line.

## The wires

The PDK has one OpenRCX rules file (typical capacitance), so there is no ready-made min or max deck. It does have min, typ and max ITF process files. `wire-corners/decks.py` builds the three decks from them. They differ only in sheet resistance, via resistance and permittivity.

- **R:** the ITF values, exactly. The flow takes R from the tech LEF, which already holds the *maximum* values (0.103 ohm/sq, 20 ohm a via; typical is 0.088 and 9). So "nominal" here meant typical C with maximum R.
- **C:** the typical rules times 4.2/4.1 (+2.44%) or 4.0/4.1. This is an upper bound on the change. A 2D solution of the ITF layers (`field.py`) gives +2.1% to +2.4% for Metal2 to Metal4, the routing layers.

This is our derivation from PDK data, not a deck qualified by IHP.

## Results at 20 ns, worst slack in ns

| Wires | Library | Setup | Hold | Recovery | Removal |
|---|---|---|---|---|---|
| shipped | slow / typ / fast | 0.617 / 7.694 / 11.318 | 0.817 / 0.429 / 0.197 | 10.506 / 13.760 / 15.783 | 0.984 / 0.507 / 0.243 |
| min | slow / typ / fast | 0.936 / 7.958 / 11.325 | 0.815 / 0.427 / 0.203 | 10.654 / 13.893 / 15.909 | 0.983 / 0.509 / 0.247 |
| typ | slow / typ / fast | 0.713 / 7.800 / 11.319 | 0.817 / 0.428 / 0.204 | 10.559 / 13.822 / 15.852 | 0.987 / 0.511 / 0.247 |
| **max** | slow / typ / fast | **0.429** / 7.580 / 11.313 | 0.818 / 0.429 / 0.197 | 10.433 / 13.714 / 15.753 | 0.989 / 0.511 / 0.245 |

- **Worst paths:** no path fails in this table. With max wires the worst setup path is `_72798_` to `_73333_`, 0.429 ns, then the paths into `_73830_`, 0.435 ns, and `_73816_`, 0.457 ns. The worst hold path with shipped and max wires is `_73125_` to `_73126_` at the fast corner. Five worst per case: `wire-corners/paths.log`.
- **Included:** 0.25 ns clock uncertainty for setup and hold, 5% derating each way, 4 ns outside each pad. Nothing was changed for these runs. For the other periods the pad delays stayed at 4 ns.
- **Highest clock, flop to flop, at slow / typ / fast:** shipped 51.59 / 81.26 / 121.31 MHz, max wires 51.10 / 80.52 / 120.23 MHz. With max wires, setup at the slow corner passes at 19.58 ns and fails at 19.57 ns.
- **Slew:** 8 pins are over our 0.75 ns limit at slow, by 0.044 ns at most, and the same 8 with max wires, by 0.061 ns. The earlier layout had 4 pins over, by 0.061 ns at most, and 12 with max wires.
- **Fan-out:** three buffers drive 9 loads against our limit of 8. The earlier layout had two over the limit, with 10 and 9 loads.
- **Latches:** `ci/latch_timing.py` on the new delays: all 5,264 pass in all nine cases (`wire-corners/latches.log`). The smallest margin is 14.0 ns. These delays carry no derating or uncertainty.

## Scaling study: not corners

The shipped wires with every R and C multiplied by a factor.

| Case, slow library | Setup |
|---|---|
| R and C x0.8 / 0.9 / 1.05 / 1.1 / 1.2 / 1.3 | 2.171 / 1.389 / 0.176 / -0.323 / -1.336 / -2.341 |
| R and C x1.06 / 1.07 | 0.079 / -0.021: first fails between +6% and +7% |
| C alone x1.06 / 1.07 | 0.091 / -0.004: first fails just under +7% |
| R alone x1.1 | 0.590 |
| R x1.343, C x1.0244 (max wires at 125 C) | 0.339 |
| C x1.206 (see below) | -1.327 |

**With every wire 10% worse, 21 flops miss setup.** The worst path runs from `_72801_` (`row0._58`) to `_73333_`, a flop in the pin logic, -0.323 ns. The next four end at `_73329_` (-0.253), `_72730_` (-0.203), `_72721_` (-0.200) and `_73342_` (-0.187). It passes at 20.33 ns (49.2 MHz). At +20%, 346 flops miss (`wire-corners/paths.log`).

Hold at the fast corner passes from x0.1 (0.067 ns) to x2 (0.101 ns) and fails at x3 (-0.079 ns, worst at `_73750_`).

Two reasons the real spread may be larger than the ITF says. Its resistances carry no temperature; the process spec gives +0.35% per K for Metal2 to Metal4 (section 3.3), which is x1.343 from 300 K to 125 C (used here for the vias too, which have no figure). And the spec allows 68 to 82 aF/um2 between metal plates (section 3.7), +20.6%, where the ITF files move by 2.4%. That limit is for large plates; putting it on every wire at once is probably harsher than a real corner. If every wire did move that far, this layout would miss by 1.327 ns.

## Not covered

Crosstalk (coupling is counted once, to ground), different layers moving in opposite directions, line width changes, and measurement: no chip exists yet.

Run again: set `RUN` and `PDK` as `wire-corners/lib.sh` says, and pull the Docker image it names. Then run `nominal.sh`, `corners.sh`, `grid.sh`, `study.sh` and `period.sh` in `wire-corners/`, in that order. GitHub deletes the layout artifact 90 days after the run, on 25 March 2027.
