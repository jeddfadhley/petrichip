# PetriChip: a protocol chip whose program is a timed Petri net

Spec v0.1, 23 Dec 2026. No RTL yet.

## 0. Idea

The program is a net: **places** hold tokens, **transitions** (rows) move them. A row can wait on a pin, wait a fixed number of clocks, change a pin and move a data bit. All 48 rows are evaluated in parallel on every 50 MHz clock, so several protocols run at once with no program counter. A host tool checks each net before loading.

## 1. Architecture

### 1.1 Sizes (8x4)

| Item | Count | Notes |
|---|---|---|
| Places | 32 | 1 bit each |
| Transitions | 48 | rows 0-31 timed (16-bit delay), rows 32-47 immediate |
| Counters | 4 x 8 bit | each has a reload register |
| Data channels | 2 | 8-bit shift register, 8-deep TX FIFO, 8-deep RX FIFO |
| Pins | 16 | same mapping as Chronium |

### 1.2 Transition row (144 bits, nine 16-bit words)

| Field | Bits | Meaning |
|---|---|---|
| IN | 32 | places that must hold a token; consumed on firing |
| OUT | 32 | places that receive a token |
| TEST0, TEST1 | 2 x 7 | place index, valid, polarity: read arc (token needed, kept) or inhibitor arc (no token allowed) |
| PG0, PG1 | 2 x 7 | pin guard: pin index, mode none/high/low/rise/fall |
| CG | 4 | counter guard: counter, none / ==0 / !=0 |
| DG | 2 | data guard: none / bit==1 / bit==0 / TX FIFO empty |
| PA0, PA1 | 2 x 7 | pin action: pin, none/HIGH/LOW/TOGGLE/DATA/RELEASE/OD_DATA |
| CA | 4 | counter action: counter, none/RELOAD/DEC |
| DA | 3 | channel, none/LOAD/SHIFT/PUSH |
| DELAY | 16 | timed rows only |

`DATA` drives the shift register's end bit as it was before the firing. `OD_DATA` releases the pin for a 1 and drives low for a 0 (open drain). `SHIFT` shifts by one and fills from the channel's configured input pin. A row with `LOAD` (pop the TX FIFO) is enabled only while that FIFO holds data, so the FIFO acts as a counting place. `PUSH` never blocks; a full RX FIFO sets a sticky overrun flag.

### 1.3 Semantics per clock

1. **Enabled(t)**: every IN place marked, test arcs satisfied, all guards true. Pins pass a two-flop synchroniser; edges compare the last two samples.
2. **Ready(t)**: each row has an age counter. If enabled and age == DELAY, the row is ready and age clears. If enabled and age < DELAY, age increments. If not enabled, age clears. So a row fires on its (DELAY+1)th consecutive enabled clock. A guard that drops restarts the wait. This gives glitch filters and clock stretching in one row. Edge guards require DELAY = 0 (assembler enforces).
3. **Conflict**: a ready row is blocked if any lower-numbered ready row shares an IN place. Lower index wins. A blocked row still blocks: one prefix-OR per place, no ripple.
4. **Step**: all ready, unblocked rows fire together (a maximal step under that rule). `M' = (M & ~consumed) | produced`.
5. **Faults** (sticky, readable, optional halt): `OVERFLOW` if a token arrives at a place that keeps one; `PINCLASH` if two firing rows act on one pin (lower index wins).

Pin changes appear on the clock after firing. Pin-in to pin-out latency is fixed (target 3 clocks).

### 1.4 Pins and host

Engine pins 0-7 are `uio` (with output enable), 8-14 are `uo_out[6:0]`; inputs 8-15 read `ui_in`. Host SPI is Chronium's: `ui_in[4]` CS_N, `ui_in[5]` SCK, `ui_in[6]` MOSI, `uo_out[7]` MISO; mode 0, command byte `{R/W, addr[6:0]}`, then 16-bit words with auto-increment, SCK at most clk/8.

| Addr | Register |
|---|---|
| 0x01 | CTRL: RUN, STEP (advance one clock), HALT_ON_FAULT, CLR_FAULT |
| 0x02 | STATUS: faults, FIFO flags |
| 0x03-08 | MARK (read; write when stopped), TOKEN_SET, TOKEN_CLR (inject or remove tokens while running) |
| 0x09-0B | PIN_OUT, PIN_OE, PIN_IN |
| 0x0C-0F | counter reload (write), value (read) |
| 0x10-13 | D0_CFG, D0_FIFO, D1_CFG, D1_FIFO (FIFO ports stream) |
| 0x18-19 | ROW_SEL, ROW_DATA (streams nine words per row) |
| 0x1A-1C | FIRED: sticky bit per row since last read |

A full load is 48 x 9 words: under 2 ms at 6 MHz SCK. Reset clears RUN and the marking.

### 1.5 Area

Estimates until first synthesis; cell areas from memory (flop about 49 um2, NAND2 about 7 um2).

| Block | Flops | Gates |
|---|---|---|
| Row config, 48 x ~124 + 32 x 16 | ~6,500 | |
| Ages, marking, counters, channels, FIFOs, SPI | ~1,100 | ~3,000 |
| Enable, conflict, step matrix (32 x 48) | | ~15,000 |
| Timers, guards, pin actions | | ~5,000 |

About 7,600 flops and 23,000 gates: roughly 0.55 mm2 of cells in 1.0 mm2, +/-30%. That is near the routing limit, and the matrix is wiring-heavy. **Fallbacks in order:** 40 rows; 24 timed rows; latch-based config. The 8x4 is filled with logic, no SRAM.

**4x2 version:** 16 places, 16 rows (all timed), 2 counters, 1 channel, about 2,300 flops. It holds one protocol at a time; the I2C net below just fits (13 places, 15 rows).

## 2. Worked nets

`B` = clocks per bit, `Q` = quarter I2C period, `n` = bit counter.

| Net | Places | Rows | Timed |
|---|---|---|---|
| UART TX | 3 | 4 | 3 |
| UART RX | 4 | 6 | 3 |
| SPI mode 0 controller | 5 | 7 | 3 |
| I2C controller (write, stretch, ACK) | 13 | 15 | 13 |
| WS2812 | 7 | 10 | 5 |
| Two senders, one wire | 7 | 8 | 6 |

**UART TX.** `IDLE -> DATA` on LOAD: pin LOW, reload 8. `DATA -> DATA` after B while n != 0: pin DATA, SHIFT, DEC. `DATA -> STOP` after B at n == 0: pin HIGH. `STOP -> IDLE` after B.

**UART RX.** `IDLE -> START` on RX fall. `START -> BITS` once RX has stayed low B/2 clocks; `START -> IDLE` if RX goes high (glitch reject). Then a self-loop every B (SHIFT, DEC) and a stop check that does PUSH or marks `FRAME_ERR`.

**SPI.** `LO -> HI` after H: SCK high, SHIFT (samples MISO), DEC. `HI -> LO` after H: SCK low, MOSI DATA. `HI -> DONE` at n == 0: PUSH. `DONE` loads the next byte, or raises CS on TX empty. The byte gap is two clocks longer than a bit.

**I2C.** Per bit: `LO -> SET` SDA OD_DATA; `SET -> RISE` SCL RELEASE; `RISE -> LO` guarded "SCL high", delay 2Q: SCL low, SHIFT, DEC. That row is clock stretching: the delay runs only while the target lets SCL be high. ACK: the controller releases SDA; the ACK row needs SCL high and SDA low for 2Q; the NACK row needs SDA high and marks `ERR`. The START row has an inhibitor arc on `ERR`, so the controller stays off the bus until the host clears that token.  Reads add about 3 places and 5 rows.

**WS2812.** `NEXT` branches on the data bit to `H0` or `H1` (pin HIGH, SHIFT, DEC); timed rows drop the line and return through `L0`/`L1`. At n == 0 a self-loop on `NEXT` loads the next byte (one extra clock per byte, inside tolerance). TX empty leads to the 280 us reset. Limit: no packet RAM, so the host must refill the 8-deep FIFO (one byte per 10 us).

**Two senders.** Two UART TX nets on one pin. Each start row also consumes `BUS_FREE`; each stop row returns it. If both are ready on one clock the lower row wins. The checker proves the two senders' `DATA`/`STOP` places are never marked together.

**Fit:** UART TX + RX, SPI and I2C together use 25 of 32 places, 32 of 48 rows, 22 of 32 timed rows. But there are only 2 channels and 4 counters, so two of the four move data at once unless a net unrolls its bits into places. This is the real concurrency limit.

## 3. Tooling

- **Net format** (`.pn`, text): `place`, `pin`, `chan`, `counter` declarations, then rows such as `RISE -> LO when SCL high after 2Q do SCL low, shift D0, dec C0`. `mutex {A.DATA A.STOP} {B.DATA B.STOP}` states properties. Several nets link into one image.
- **Assembler** `pnasm`: emits the row words and register writes and a Graphviz picture. Rejects edge guards with a delay and over-budget nets.
- **Model** `petrichip.model`: Python, one call per clock, the executable form of section 1.3.
- **Checker** `pncheck`: explicit breadth-first reachability over (marking, counters), with pins, data bits and FIFO state left free. Timing and priority only remove behaviour, so safety results are sound for the chip: 1-safety (no `OVERFLOW`), no `PINCLASH`, declared mutexes. It also reports dead markings. **Limits:** the abstraction can raise false alarms; "waits forever on a pin" depends on the outside world and is reported as a wait, not a deadlock; timing properties are not checked here; the search stops at 10^7 states and then says "unknown". The four-protocol image should be near 10^6.
- **Viewer**: STEP mode plus MARK reads give a token-by-token animation beside the pin waveform, exact in clocks.

## 4. RTL in Hardcaml, and verification

**Language.** Owner decision: RTL is written in Hardcaml (OCaml), generating Verilog. The Mac has no OCaml yet; see gate G0.

**Modules** (`hw/`, `I`/`O` interfaces via `ppx_hardcaml`): `Config` (functor over places, rows, timed rows; the 4x2 is the same code), `Row` (enable, age, ready; `Signal` combinators), `Step` (conflict and marking update over a list of rows), `Pins`, `Channel`, `Spi_host` and `Regs` (`Always` state machines), `Top`.

**Verilog.** `dune build @rtl` runs `Rtl.print` and writes `src/petrichip.v`; a hand-written `src/project.v` holds the `tt_um_*` wrapper. The generated file is committed, so the Tiny Tapeout flow needs no OCaml. CI regenerates it and fails on any diff.

**Tests.**
1. Hardcaml `Cyclesim` expect tests, one per semantic rule.
2. cocotb on the generated Verilog: every net in section 2 against the Python model, compared every clock, plus random nets.
3. SymbiYosys on the generated Verilog with a free configuration: a row fires exactly on its (DELAY+1)th enabled clock; the marking update equals the formula; no blocked row fires; fault flags are exact.
4. Gate-level simulation of the worked nets from the first harden on.
5. Tiny Tapeout harden and precheck.

## 5. Plan, gates, kill criteria

| Dates | Work | Gate |
|---|---|---|
| 23-24 Dec | opam, OCaml 5, hardcaml, ppx_hardcaml on macOS; a counter to Verilog, through yosys and a TT harden | **G0.** Fails by end of 24 Dec: write plain Verilog instead |
| 25-29 Dec | Python model, assembler, UART and SPI nets; `Row`/`Step` RTL; first synthesis | **G1** 29 Dec: area known. Over budget after the three fallbacks: kill |
| 30 Dec-4 Jan | Full RTL, SPI host, lockstep cocotb, all six nets, checker | **G2** 4 Jan: six nets pass on RTL, 50 MHz timing closes |
| 5-9 Jan | Formal, gate-level, harden, precheck, four-at-once demo | **G3** 9 Jan: precheck and gate-level clean |
| 10-13 Jan | Write-up, viewer, freeze 13 Jan | |

**Kill if:** G1 or G3 fails.

## 6. Prior art

Petrify and Workcraft synthesise asynchronous controllers from signal transition graphs at design time. Many papers map Petri nets to FPGA logic, one flop per place. PLCs run net-like programs (Grafcet/SFC, IEC 61131-3). Time Petri nets (Merlin) and their checkers (TINA, Romeo) cover the timed theory; inhibitor arcs and priorities are textbook. What PetriChip adds is narrower: the net is loaded after fabrication into a fixed synchronous array, aimed at wire protocols, with a per-program checker and a clock-exact model. We have not found a taped-out chip of this kind, and have not searched well enough to claim there is none.

