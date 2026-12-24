# PetriChip

PetriChip is a protocol chip that you program with a timed Petri net, loaded over SPI. It targets Tiny Tapeout on IHP SG13CMOS5L, using 8x4 tiles, and meets 50 MHz with nominal wiring.

When two senders share a wire, a net gives the wire one token, and only the sender holding it may drive. `nets/` has UART, SPI, I2C, WS2812, GPIB and Modbus, and a checker looks for clashes before you load a net.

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

On an Apple silicon Mac, `make test` takes about 15 seconds, and the other two about 2 minutes each. `make smoke` prints two "Latch inferred" warnings. They are expected, because the rows are stored in latches.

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
| [`notes/WIRE-CORNERS.md`](notes/WIRE-CORNERS.md) | the same layout with worse wires: it misses 50 MHz by 0.049 ns |
| `gates/`, `notes/GATES.md` | tests on the layout's netlist, and how to repeat them |
| `blind/` | rules of a blind programming test, fixed before it began |
