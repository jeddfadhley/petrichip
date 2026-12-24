# Wiring corners (24 Dec)

**Does the shipped layout meet 50 MHz when the wires are worse than nominal? No, not quite.** With our own maximum-wire models, built from PDK data, setup at the slow corner misses by 0.049 ns, on 2 flops. It passes at 20.05 ns (49.87 MHz). If the wire resistance is also taken at 125 °C, it misses by 0.122 ns and passes at 20.13 ns (see the scaling study). Hold, recovery, removal and the row latches pass with the minimum, typical and maximum models.

These are calculated figures for run 51513358370 (netlist d3e2a218). OpenSTA and OpenROAD come from the LibreLane image of the layout run. The shipped files give the shipped 0.1944 and 0.1876 ns again, and extracting again with the shipped rules gives the shipped SPEF, line for line.

## The wires

The PDK has one OpenRCX rules file (typical capacitance), so there is no ready-made min or max deck. It does have min, typ and max ITF process files. `wire-corners/decks.py` builds the three decks from them. They differ only in sheet resistance, via resistance and permittivity.

- **R:** the ITF values, exactly. The flow takes R from the tech LEF, which already holds the *maximum* values (0.103 ohm/sq, 20 ohm a via; typical is 0.088 and 9). So "nominal" here meant typical C with maximum R.
- **C:** the typical rules times 4.2/4.1 (+2.44%) or 4.0/4.1. This is an upper bound on the change. A 2D solution of the ITF layers (`field.py`) gives +2.1% to +2.4% for Metal2 to Metal4, the routing layers. At +2.13% on every wire, setup still misses, by 0.018 ns.

This is our derivation from PDK data, not a deck qualified by IHP.

## Results at 20 ns, worst slack in ns

| Wires | Library | Setup | Hold | Recovery | Removal |
|---|---|---|---|---|---|
| shipped | slow / typ / fast | 0.194 / 7.518 / 11.336 | 0.834 / 0.433 / 0.188 | 10.322 / 13.634 / 15.694 | 0.960 / 0.494 / 0.236 |
| min | slow / typ / fast | 0.531 / 7.770 / 11.342 | 0.832 / 0.437 / 0.197 | 10.498 / 13.793 / 15.843 | 0.960 / 0.496 / 0.239 |
| typ | slow / typ / fast | 0.258 / 7.587 / 11.337 | 0.833 / 0.438 / 0.197 | 10.393 / 13.713 / 15.779 | 0.963 / 0.497 / 0.239 |
| **max** | slow / typ / fast | **-0.049** / 7.367 / 11.331 | 0.836 / 0.437 / 0.191 | 10.248 / 13.586 / 15.663 | 0.965 / 0.497 / 0.238 |

- **Failing paths:** `_72808_` (`row0._65`) to `_73342_`, -0.049 ns; and into `_72721_`, -0.012 ns. Next is `_72730_`, +0.003 ns. The same three are worst with all four sets of wires. The worst hold path is `_73685_` to `_73684_` at the fast corner. Five worst per case: `wire-corners/paths.log`.
- **Included:** 0.25 ns clock uncertainty for setup and hold, 5% derating each way, 4 ns outside each pad. Nothing was changed for these runs. For the other periods the pad delays stayed at 4 ns.
- **Highest clock, flop to flop, at slow / typ / fast:** shipped 50.49 / 80.11 / 119.26 MHz, max wires 49.88 / 79.16 / 118.38 MHz.
- **Slew:** 12 pins are over our 0.75 ns limit at slow with max wires, against 4 shipped.
- **Latches:** `ci/latch_timing.py` on the new delays: all 5,264 pass in all nine cases. The smallest margin is 13.9 ns. These delays carry no derating or uncertainty.

## Scaling study: not corners

The shipped wires with every R and C multiplied by a factor.

| Case, slow library | Setup |
|---|---|
| R and C x0.8 / 0.9 / 1.05 / 1.1 / 1.2 / 1.3 | 1.726 / 1.085 / -0.316 / -0.830 / -1.857 / -2.872 |
| C alone x1.015 / 1.02 | 0.045 / -0.005: first fails just under +2% |
| R alone x1.1 | 0.174 |
| R x1.343, C x1.0244 (max wires at 125 C) | -0.122; passes at 20.13 ns |
| C x1.206 (see below) | -1.870 |

Hold at the fast corner passes from x0.1 (0.068 ns) to x2 (0.077 ns) and fails at x3 (-0.113 ns).

Two reasons the real spread may be larger than the ITF says. Its resistances carry no temperature; the process spec gives +0.35% per K for Metal2 to Metal4 (section 3.3), which is x1.343 from 300 K to 125 C (used here for the vias too, which have no figure). And the spec allows 68 to 82 aF/um2 between metal plates (section 3.7), +20.6%, where the ITF files move by 2.4%. That limit is for large plates; putting it on every wire at once is probably harsher than a real corner.

## Not covered

Crosstalk (coupling is counted once, to ground), different layers moving in opposite directions, line width changes, and measurement: no chip exists yet.

Run again: set `RUN` and `PDK` as `wire-corners/lib.sh` says, and pull the Docker image it names. Then run `nominal.sh`, `corners.sh`, `grid.sh`, `study.sh` and `period.sh` in `wire-corners/`, in that order. GitHub deletes the layout artifact on 24 March 2027.
