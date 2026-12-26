# PetriChip

PetriChip is a protocol chip that you program with a timed Petri net, loaded over SPI. It targets Tiny Tapeout on IHP SG13CMOS5L, using 8x4 tiles, and meets 50 MHz with nominal wiring.

When two senders share a wire, a net gives the wire one token, and only the sender holding it may drive. `nets/` has UART, SPI, I2C, WS2812, 1-Wire reset, GPIB and Modbus, and a checker looks for clashes before you load a net.

This is the core of a UART sender, from [nets/uart_tx.pn](nets/uart_tx.pn). Each row moves a token from one place to another.

```
place IDLE* DATA STOP
IDLE -> DATA  do load D0, UTX low, reload n
DATA -> DATA  when n != 0 after B-1 do UTX data D0, shift D0, dec n
DATA -> STOP  when n == 0 after B-1 do UTX high
STOP -> IDLE  after B-2
```

[docs/info.md](docs/info.md) explains how it works and how to test it. [SPEC.md](SPEC.md) has the full rules and registers.

All results so far come from simulation, formal proof and layout. No chip has been made.

## Run the checks

You need Python 3.11 or newer, make, [Icarus Verilog](https://github.com/steveicarus/iverilog) and [Yosys](https://github.com/YosysHQ/yosys). On a Mac with Homebrew, `brew install python icarus-verilog yosys` installs all but make, which comes with the Xcode command line tools. Clone into a path without spaces, because the test Makefile cannot handle them. From the root of the clone:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r test/requirements.txt
make test                        # the chip's Verilog, driven through its pins
python -m pytest -q sw/tests     # model, assembler and net checker
make smoke                       # compile and generic synthesis
```

On an Apple silicon Mac, `make test` takes about 15 seconds, `sw/tests` 2 to 3 minutes and `make smoke` about 2 minutes. `make smoke` prints two "Latch inferred" warnings. They are expected, because the rows are stored in latches.

## Regenerate the Verilog

`src/petrichip_core.v` is generated from the Hardcaml in `hw/`, and the generated file is committed. You only need OCaml if you change `hw/`. With [opam](https://opam.ocaml.org) installed:

```sh
opam switch create petrichip 5.3.0
opam install --switch=petrichip dune.3.25.0 base.v0.17.3 stdio.v0.17.0 hardcaml.v0.17.1 ppx_hardcaml.v0.17.1 ppx_jane.v0.17.0
make verilog
git diff --exit-code src/        # no output: the file matches
```

## Where things are

| Path | Contents |
|---|---|
| `src/` | Verilog for the chip, and the layout settings |
| `host/` | library that loads a net and moves bytes; `host/README.md` starts with an example |
| `hw/` | Hardcaml source |
| `sw/petri/` | assembler, model and net checker; `netfmt.md` describes the net format |
| `nets/` | example nets; `nets/README.md` lists what each one does and its tests |
| `nets/demos/` | larger nets, such as GPIB, an I2C bus monitor and a railway junction; `nets/demos/README.md` explains each |
| `web/` | net viewer: open `web/index.html` in a browser |
| `test/`, `sw/tests/`, `hw/test/` | tests |
| `formal/`, `notes/FORMAL.md` | formal checks, and what they cover |
| `notes/TIMING.md` | layout results, with nominal wiring |
| [`notes/WIRE-CORNERS.md`](notes/WIRE-CORNERS.md) | the same layout with worse wires: it meets 50 MHz with our own maximum-wire models, by 0.429 ns, and misses by 0.323 ns with every wire 10% worse |
| `checker2/`, [`notes/SECOND-CHECKER.md`](notes/SECOND-CHECKER.md) | a second net checker, and where the two disagreed |
| [`notes/BLIND-SECOND-CHECK.md`](notes/BLIND-SECOND-CHECK.md), [`notes/BLIND-CATCHES.md`](notes/BLIND-CATCHES.md) | the second checker on the blind round's 78 nets, and how often `pncheck` caught a real fault in a draft: once in 8 |
| [`notes/HEAD-TO-HEAD.md`](notes/HEAD-TO-HEAD.md) | seven jobs against an RP2350 microcontroller, in simulation: the RP2350 wins six, one is a tie, PetriChip wins none |
| [`notes/SMALL-FPGA.md`](notes/SMALL-FPGA.md), [`notes/FIXED-CIRCUITS.md`](notes/FIXED-CIRCUITS.md) | the same protocols on a small FPGA, and as fixed circuits |
| [`notes/ALL-NETS.md`](notes/ALL-NETS.md) | the 20 nets that fit the shipped chip, loaded through its pads and compared with the model on every clock |
| [`notes/OUTSIDE-DECODERS.md`](notes/OUTSIDE-DECODERS.md) | the nets read by sigrok, and recordings of real devices replayed into simulated nets |
| [`notes/TOLERANCE.md`](notes/TOLERANCE.md) | how much timing error and noise the listening nets take |
| [`notes/THROUGHPUT.md`](notes/THROUGHPUT.md) | how many bytes a second the host link sustains |
| [`demos/living-dish/`](demos/living-dish/) | a page that shows a host program grow a net from recordings of one wire, in simulation. Download it and open `index.html` |
| `evidence/`, `scripts/` | logs, data and scripts behind these notes |
| `gates/`, `notes/GATES.md` | tests on the layout's netlist, and how to repeat them |
| `blind/` | a blind programming test, in simulation: AI agents wrote nets from the manual. 56 of 68 protocols passed, and 6 of 10 invented ones. Rules, [results](blind/RESULTS.md) and [deviations](blind/DEVIATIONS.md); start with [this guide](blind/RESULTS-README.md) |
