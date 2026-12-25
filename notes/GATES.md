# Tests on the shipped layout's own netlist

25 December 2026. Everything here is simulation or proof on files. No chip exists, and none of this is a hardware result.

## The files

All but the last two come from layout run 51771551868 of this repository, config `feat-safe`, artifact `GDS_logs-feat-safe`, folder `runs/wokwi/final`. The netlist is also here, compressed: `gates/netlist/tt_um_petrichip.nl.v.gz` (8.5 MB unpacked). The two SDF files are not: they are 32 MB each. GitHub deletes the artifact 90 days after the run, on 25 March 2027.

| File | SHA-256 |
|---|---|
| `nl/tt_um_petrichip.nl.v`: the netlist as laid out, and the one in the Tiny Tapeout submission | `12e4f2cd36b06a27a0d216e7ba607aca297ee60fc4a4380848ebaeb821eb373f` |
| `sdf/nom_slow_1p08V_125C/...sdf` | `31609bd4708e76ef4641341f39138fd47ad8518450b2f9abeb9ed371354542a9` |
| `sdf/nom_fast_1p32V_m40C/...sdf` | `a6197ec3818a2a0a4fc0c182dbf8061f770a813444143031d69f63965624d3c3` |
| `src/petrichip_core.v`: the RTL | `6251701ca0c71de97fd7619b80dbd3a01dd7a35b7ec6cd73a3b4e95b41807b6a` |
| PDK `sg13cmos5l_stdcell.v`, commit `e73adb40` | `485945f1b167daa68354548f46c95bdbff7d931516fc5b4edd47f2e2cd555735` |

The netlist has 1,233 flops and 5,264 latches. `gates/env.sh` stops a run if the netlist, the core or the cell models have another hash.

## Results

| # | Test | Result | Log in `gates/logs` |
|---|---|---|---|
| 1 | Fuzz against a separate reference model, `ref.h`, every pad, every clock, no delays | 0 of 460 random runs differ, 49,975,776 clocks compared (400 random nets, 60 echo nets with a fast host) | `fuzz.log` |
| 1 | Planted faults, one at a time, same fuzz | 17 of 30 caught within 60 runs | `faults.log` |
| 2 | UART bit on the gates, no delays | all 28 edges of four back-to-back frames fall on whole multiples of 434 clocks, and 23 gaps are exactly 434. Bytes 0x55 0x55 0x00 0xA6 read back | `uart.log` |
| 2 | Eight nets, 40,000 clocks each, gates against RTL, no delays | 0 clocks differ in any net. A host and partner one clock late change every trace | `nets-corrected.log` |
| 3 | The layout's SDF at 20 ns, slow and fast corner: `uart_tx.pn` (69,031 clocks) and `four.pn` (80,379 clocks), both loaded over SPI | 0 clocks differ from the RTL; 0 setup, hold, recovery or pulse-width messages from the first clock edge on | `timing.log` |
| 4 | Equivalence of the RTL and the netlist, stored bit by stored bit | proved equal; nothing unmatched except seven RTL flops proved to stay 0 | `equiv.log` |
| 4 | The same planted faults through the equivalence check | 30 of 30 caught | `faults-equiv.log` |

Every run here is on the shipped layout. `nets.log` is the one exception: it is kept from an earlier layout of the same RTL, with the first versions of `gpib_talker` and `spi_dev`.

`timing.log` and `magic-drc.log` were made on the same layout built in another run: its netlist, SDF files and GDS equal those of run 51771551868 apart from the dates inside them, so the hashes of the SDF files and the GDS in those logs differ.

The run of the eight nets does not exercise the correction of `spi_dev`. The net gets random levels there, not whole SPI bytes, and 7 of its 10 rows fire. Three never do: the row that the correction added, which stores a last byte that ends with the clock high; the row that stores every other byte; and the row that releases DMISO in IDLE. We ran the same test on the RTL to see which rows these are. The correction is tested on the RTL by the replay in [OUTSIDE-DECODERS.md](OUTSIDE-DECODERS.md) and on the model by `sw/tests`.

Part 2's eight nets and all of part 3 were run on GitHub's Ubuntu machines; logs in `gates/logs`. The rest ran on a Mac.

`ref.h` was written from a draft of the chip's manual that is not in this repository. Its comments give that draft's section numbers.

The 30 faults are three each of ten kinds: swapped pins (three kinds of cell), a latch stuck shut or open, a latch fed from its neighbour, a flop stuck, a reset pin cut, a NAND turned into a NOR, an inverter into a buffer. The cells were drawn at random and the survivors were not redrawn.

The fuzz missed 13. All 13 do change the logic, because the equivalence check catches each one. So a clean fuzz alone can miss a single wrong cell, in a row or a counter bit it seldom uses. The main fuzz ran 400 random nets, the fault runs at most 60. The equivalence check is the stronger evidence here.

## 3: how the timing run works

Simulator: OSS CVC 7.00b, built from commit `1c5e043e`. Icarus 13 was tried first and cannot do this: it applies path and wire delays but prints "Timing checks are not supported".

Inputs change 4 ns after the clock pad rises and outputs are read 4 ns before the next rise, which are the layout's own input and output constraints. The expected pads come from the RTL (`gates/vectors.py`). The slow run uses the largest number of each min:typ:max group, the fast run the smallest.

Three changes were needed. They are in `gates/timed_cells.py` and `gates/timed_sdf.py`.

- **The flop and latch models.** CVC ignores the `delayed_*` outputs of `$setuphold` and `$recrem`, so the PDK's models get no input. `$setuphold` became `$setup` and `$hold`, `$recrem` became `$recovery` and `$removal`, and the cell reads its pins directly.
- **Negative hold numbers.** CVC turns -0.1 into +0.1. The script does so openly. The run is stricter than the library there. Of the 12,994 hold numbers, 12,992 are zero or negative in the fast corner and 12,862 in the slow one.
- **Removal is not checked.** All 1,233 removal numbers are zero or negative, and CVC looks in the wrong direction for this check. They are set to 0.

Controls:

| Control | What happened |
|---|---|
| `check_cells.v`, one flop and one latch with known numbers | path delay, wire delay, setup, hold and recovery each act as they should; removal does not |
| Slow corner at 12 ns | 37 setup and hold messages after reset, 12,540 clocks with a wrong pad |
| Slow corner at 10 ns | 6 messages, 30,298 clocks with a wrong pad |
| Slow corner at 6 ns, first 3,000 clocks | 35 messages |
| Slow corner at 16 and 14 ns | messages only at the very first clock edge, while reset is still settling; no wrong pad |
| Fast corner, clock buffer `clkbuf_leaf_50_clk` 0.6 ns late | 52 hold and 10 setup messages, 2 clocks with a wrong pad |
| The same buffer 1.5 ns late | 8 messages, 217 clocks with a wrong pad |
| The same buffer 0.3 ns late | nothing: within the margin |

A message appears only when data moves inside a cell's window of about 0.2 ns. Data that comes much later is simply wrong data, so a clean run needs both: no message, and no wrong pad.

CVC can also lose the unknown value a violation should cause if the output was already changing (`timing-cells.log`, D and F). The verdict therefore counts the messages.

Before the first clock edge there are 187 messages at the slow corner and 145 at the fast one. They come from the unknown power-up state settling under reset.

One run on the way was thrown away. The SDF step had crashed, the simulator went on without delays, and even 10 ns looked clean. The script now stops a build whose SDF step fails and marks such a run as not valid.

## 4: how the equivalence check works

Yosys cuts both designs at every flop and latch and pairs the bits by the name of their output net. ABC then has to prove that the data, clock, gate and reset pin of each pair, and every output pad, are the same function of the pads and stored bits: 14,234 pins of stored bits and 24 output pads.

All 6,497 stored bits of the netlist have a partner, found by name. The RTL has 6,510. Six are second copies of a flop with the same data, clock and reset; Yosys merged them (`opt_merge`). The other seven are bits 5 to 11 of FAULT_INFO, which the netlist holds at 0. The check includes that their data is always 0. Nothing is left unmatched.

If both start in the same state, they stay the same for ever, with no limit on clocks. It relies on Yosys, ABC and the PDK's cell functions being right. It treats time as clock steps, so it says nothing about delays or glitches on latch gates.

## What this does not show

- Hardware. These are the PDK's models, not silicon.
- Timing of all paths. The SDF runs use two nets. The slowest path they use is well short of the worst one: static timing leaves 0.62 ns at 20 ns, while `four.pn` still ran at 14 ns. Static timing covers the rest.
- Other wiring corners, supply drop, noise, crosstalk or clock jitter. The SDFs are the nominal wiring only. Static timing with other wires is in [WIRE-CORNERS.md](WIRE-CORNERS.md).
- Asynchronous inputs. The timing runs change the pads at a safe moment.
- Long pauses in the fuzz. Its rows almost always wait under 360 clocks, so the upper bits of the wait counters are hardly used. The equivalence check covers their logic.
- That the netlist matches the drawn layout. That is LVS, in the layout run.

## Repeat it

**The equivalence check** needs a shell, curl, Python 3 and Yosys with `yosys-abc`. The log used Yosys 0.69. From the root of a clone:

```sh
sh gates/get_cells.sh       # downloads the PDK's cell models, 0.1 MB
sh gates/run_equiv.sh       # about 3 minutes
```

The last line must begin `Networks are equivalent.` The script's exit code does not tell you the result.

To see it fail, turn one NAND into a NOR in a copy of the netlist:

```sh
sed 's/sg13cmos5l_nand2_1 _47034_ /sg13cmos5l_nor2_1 _47034_ /' gates/build/tt_um_petrichip.nl.v > gates/build/one_fault.v
diff gates/build/tt_um_petrichip.nl.v gates/build/one_fault.v      # one line differs
sh gates/run_equiv.sh build/one_fault.v
```

Now it must say `Networks are NOT EQUIVALENT.` The path is relative to `gates/`.

**The rest** also needs Icarus Verilog, and Verilator 5 for the fuzz.

```sh
sh gates/run_uart.sh                  # part 2, UART bit
sh gates/run_fuzz.sh                  # part 1 and its planted faults, about 90 minutes
python3 gates/faults.py 3 1 equiv     # part 4, all 30 planted faults
make -C gates -f vectors.mk           # records the RTL's pads again; needs test/requirements.txt
```

The recorded pads are already in `gates/vec`. The scripts write new logs over the ones in `gates/logs`, except the equivalence check, which prints.

**Part 2's eight nets and part 3** need a fresh Ubuntu 24.04 machine, and the GitHub command line tool, signed in. `gates/ci/setup.sh` builds the simulator in a folder next to the clone and downloads the layout artifact of run 51771551868 (the earlier one was 557 MB). Then `gates/ci/nets` runs the eight nets and `gates/ci/go` the timing. The download works until 25 March 2027.
