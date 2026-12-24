# Why not a small FPGA?

For these four protocols a small FPGA holds everything `nets/four.pn` does, adds CRC-16, has room left, and turns a
one-line change into a new bitstream in under 3 s. PetriChip's check of the same change takes 14 s.
There is no FPGA board here: this is build and simulation only.

Both sides ran on one GitHub runner, five runs each, medians. The change is 115,200 to 230,400 baud, one line on either
side. Without CRC / with CRC:

| | iCE40 HX1K | iCE40 UP5K | ECP5 25F | PetriChip, `four.pn` |
|---|---|---|---|---|
| Used | 688 / 790 of 1,280 cells (54 / 62%) | 697 / 801 of 5,280 (13 / 15%) | 627 / 646 of 24,288 (2.6 / 2.7%) | 35 of 40 rows, 22 of 24 timed, 4 of 4 channels; no CRC, the host does it |
| Top clock, ten builds | 120 to 143 / 109 to 124 MHz | 50 to 54 / 43 to 50 MHz | 172 to 186 / 161 to 184 MHz | designed for 50 MHz |
| From a clean start | 1.7 / 1.6 s | 1.4 / 1.8 s | 2.4 / 2.6 s | assemble 0.03 s, `pncheck` 14.5 s |
| After the change | 1.3 / 1.5 s | 1.4 / 1.7 s | 2.3 / 2.6 s | assemble 0.03 s, `pncheck` 14.4 s |
| Load, from documents | 13 to 53 ms, typical [1] | 50 to 140 ms, maximum [2] | 72 ms, worked out [3] | 1.04 ms at 6.25 MHz SCK, 26 ms at the host library's default 250 kHz, simulated [4] |
| On the desk | 2.2 GB of open tools, Verilog, pin file, board with flash; starts by itself | same | same | Python, 140 kB of tools, one text file; a host must load it at each power-up |
| Checked before it runs | syntax, fit, timing at 50 MHz | same | same | fit; no lost token, pin clash or deadlock in any of 190,608 states |

- **UP5K is tight at 50 MHz**: 9 of 10 builds met it without CRC, 4 of 10 with it, and nextpnr refuses the others. A 25 MHz
  clock with adjusted constants cures that (simulated).
- **Neither side's checks show that a protocol is right.** That takes simulation: 1.9 s for the FPGA design, all four
  at once. `pncheck` ignores timing, and lost tokens and pin clashes are faults of PetriChip's own design that this Verilog can't have.
- **`pncheck` on `uart_tx.pn` alone takes 0.04 s.** The 14 s is for all four nets as one image, which is what gets loaded.
- **The FPGA could avoid this rebuild** by putting the baud rate in a register the host writes.

What is left for PetriChip: a load of about 1 ms if the host drives SCK at 6.25 MHz (at the library's default it is no faster than the
HX1K), small tools and an exhaustive check nobody has to write a bench for.

## Predictions that were wrong (`small-fpga/PLAN.md`)

- Size: HX1K 60 to 80% (70 to 90% with CRC), was 54 and 62%. UP5K 15 to 20%, was 13% without CRC.
- Build time: 5, 8 and 15 s, was 1.3 to 2.6 s. Change within 10% of a clean build: not on HX1K without CRC (21% less, noisy runs).
- `pncheck` 15 to 25 s: 14.4 s here (18.5 s on another runner, in the one-run trial).

Files: `small-fpga/` (`test.sh` simulates RTL and netlists, with two controls that must fail; `bench.py` times; `log/`, where one line's folder name was shortened for publication).
Yosys 0.72, nextpnr 0.11.1. [1] Lattice DS1040 3.4, page 3-17, by flash speed. [2] FPGA-DS-02008 2.0, table 4.23. [3] 4.45 Mb uncompressed
(FPGA-TN-02039 2.6, table 4.1) at 62 MHz on one data line (FPGA-DS-02012 3.4). Our compressed file is 0.87 Mb: 14 ms.
[4] `load` in `host/petrichip.py` on the Python model: 19 frames, 6,488 bits, for any net. The host's own computing is not counted.
