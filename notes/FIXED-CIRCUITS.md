# What the flexibility costs

A chip that does one protocol is far smaller than PetriChip. This note says by how much.

We wrote a plain UART (send and receive), an SPI controller and an I2C controller: `notes/fixed-circuits/fixed.v`. Each does what the matching library net does, with 4-byte FIFOs like PetriChip's. All went through LibreLane 3.1.0rc1 with the chip's library and synthesis settings, as far as synthesis and the timing step before layout. PetriChip's row comes from those same two steps of run 51513358370, an earlier layout of the same RTL. The shipped layout was made with LibreLane 3.1.0, and its synthesis gives the same cells and area.

| Circuit | Cells | Area, um2 | PetriChip is | Top clock, slow corner | Typical corner |
|---|---|---|---|---|---|
| Fixed UART, send and receive | 463 | 10,590 | 54 times larger | 375 MHz | 548 MHz |
| Fixed SPI controller | 351 | 8,117 | 71 times larger | 314 MHz | 464 MHz |
| Fixed I2C controller | 332 | 6,192 | 93 times larger | 305 MHz | 452 MHz |
| All three, added up | 1,146 | 24,899 | 23 times larger | | |
| **PetriChip** | 43,099 | 575,240 | | 46 MHz | 72 MHz |

Without FIFOs the three are 4,518, 1,969 and 3,119 um2.

So for one known protocol, a fixed circuit wins on area and speed. PetriChip's area buys a protocol that can be changed after the chip is made.

## Reading the numbers

- **The clocks are estimates for comparing, not speeds to promise.** They are 1 / (20 ns - worst flop-to-flop slack), with ideal clocks and no wires. Layout changes them: PetriChip meets 50 MHz with nominal wiring ([WIRE-CORNERS.md](WIRE-CORNERS.md)) after the layout tools resize its gates, and the small circuits would lose some speed to wires.
- **Resets and pads are left out of the clock column.** At this step PetriChip's reset drives 1,231 flops with no buffers. Counting that path gives 26.6 MHz at the slow corner and 38.5 MHz at the typical one. Pad paths carry 8 ns of allowances for the outside.
- **The comparison favours the fixed circuits.** Their bit times are constants, and they have no host SPI port, no registers to read back and no debugging. PetriChip has all of these, and four channels.
- The fixed circuits were not laid out.

## Do they do the same thing?

`compare.py` runs each net on the Python model at the shipped sizes, with the reference peers of `sw/tests/test_nets.py` and a random host. It plays the same pad levels and host actions into `fixed.v` and compares every output, error flag and received byte on every clock. The runs include glitches, bad stop bits, full FIFOs, clock stretching and refused bytes.

All 13 runs, 1,696,169 clocks: no difference. As a control, each run is repeated with the bit time one clock longer, and every one of those differs. This is simulation of the Verilog source, not of the synthesised gates.

## Repeat it

    python3 notes/fixed-circuits/compare.py            # needs iverilog; log in compare.log
    bash notes/fixed-circuits/synth.sh WORK_DIR        # needs Docker and the PDK

`table.log` has the output. `synth.sh` prints its first six rows, the fixed circuits. The last row, `wokwi`, is PetriChip. It comes from that run's own reports: `python3 notes/fixed-circuits/table.py WORK_DIR RUN_DIR`, with the `runs/wokwi` folder of run 51513358370.
