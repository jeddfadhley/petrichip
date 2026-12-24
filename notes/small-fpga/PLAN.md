# Plan: why not a small FPGA?

Written before any FPGA build. The commits that show this order are in the development history, not in this repository. The question: a small FPGA would hold all four protocols of
`nets/four.pn`, with checksums. How long does its build take, and how long do PetriChip's tools take per change?
There is no FPGA board. Everything here is build and simulation.

## What is built

- `top.v`: UART send, UART receive, SPI controller, I2C controller from `fixed.v` (hand-written, clock for clock
  equal to the library nets), behind a simple SPI host port, 4-byte queues. 50 MHz, the constants of `four.pn`.
- The same with `CRC=1`: CRC-16/MODBUS over the UART, appended on send, checked on receive.
- One testbench runs all four protocols at the same time against a sender, receivers, a device and a target.
  It must fail on a wrong bit time and on a wrong CRC polynomial.

## What is measured

| | FPGA | PetriChip |
|---|---|---|
| Change | `B = 434` to `217` (115200 to 230400 baud), one line of Verilog | the same line of `four.pn` |
| Steps after it | `make`: Yosys, nextpnr, pack | assemble, `pncheck` |
| Parts | iCE40 HX1K, iCE40 UP5K, ECP5 25F | shipped sizes, `feat-safe` |
| Runs | five clean, five after the change, wall time | five of each step |
| Also | cells, share of the part, top clock from nextpnr (five seeds) | rows, places, channels used |
| Load | configuration time from the datasheet | load time from the manual |

Both sides run on one GitHub Ubuntu runner, one after the other. nextpnr is not on the Mac, and nothing is
installed there; `pncheck` is timed there too. Clean = the build directory is deleted. After the change = the old
outputs are there and `make` decides what to rerun. Every ordinary advantage goes to the FPGA: current open tools,
no debug options, default effort, and the checks it doesn't need are not counted against it.
Installing the tools is timed once and reported apart.

## Known before the predictions

`pncheck` on `four.pn` takes about 14 s on this Mac (seen twice). Yosys on ASIC cells gave 308 flip-flops for the
three fixed circuits with queues.

## Predictions

1. Both versions fit all three parts. HX1K: 60 to 80% of 1,280 cells, 70 to 90% with CRC. UP5K: 15 to 20%. ECP5 25F: under 5%.
2. Top clock, worst seed: HX1K above 100 MHz, UP5K 40 to 55 MHz (may miss 50), ECP5 above 150 MHz.
3. Build: HX1K about 5 s, UP5K about 8 s, ECP5 about 15 s. The one-line change costs the same as a clean build,
   within 10%, because the open flow starts again from the top.
4. Assembling takes under 0.3 s. `pncheck` takes 15 to 25 s on the runner, so **the FPGA build is faster than our check**
   on both iCE40 parts.
5. Loading: PetriChip 1 ms (manual), FPGA tens of ms or more (datasheet).
6. CRC costs the FPGA under 150 cells. PetriChip has no CRC: the host does it.
