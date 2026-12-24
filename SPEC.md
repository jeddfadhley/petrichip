# PetriChip: a protocol chip whose program is a timed Petri net

Spec v0.2, 24 Dec 2026. The design is finished: preset `feat-safe`, start-high option included. Its RTL is `src/petrichip_core.v`. It has been simulated, formally checked and laid out ([notes/FORMAL.md](notes/FORMAL.md), [notes/TIMING.md](notes/TIMING.md)). No chip has been made.

Sections 0 and 1.1 to 1.5 describe that design. The area estimate (1.6), the "Fit" paragraph (2) and the plan (5) are the original ones of 23 Dec, kept as a record.

## 0. Idea

The program is a net: **places** hold tokens, **transitions** (rows) move them. A row can wait on a pin, wait a fixed number of clocks, change a pin and move a data bit. All 40 rows are evaluated in parallel on every 50 MHz clock, so several protocols run at once with no program counter. A host tool checks each net before loading.

## 1. Architecture

### 1.1 Sizes (8x4)

| Item | Count | Notes |
|---|---|---|
| Places | 32 | 1 bit each |
| Transitions | 40 | rows 0-23 timed (16-bit delay), rows 24-39 immediate |
| Counters | 8 x 8 bit | each has a reload register |
| Data channels | 4 | 8-bit shift register, 4-deep TX FIFO, 4-deep RX FIFO |
| Pins | 16 | mapping in 1.4 |

### 1.2 Transition row (nine 16-bit words)

| Field | Bits | Meaning |
|---|---|---|
| IN | 32 | places that must hold a token; consumed on firing |
| OUT | 32 | places that receive a token |
| TEST0, TEST1 | 2 x 7 | place index, valid, polarity: read arc (token needed, kept) or inhibitor arc (no token allowed) |
| PG0, PG1 | 2 x 7 | pin guard: pin index, mode none/high/low/rise/fall |
| CG | 5 | counter guard: counter, none / ==0 / !=0 |
| DG | 2 | data guard: none / bit==1 / bit==0 / TX FIFO empty |
| PA0, PA1 | 2 x 7 | pin action: pin, none/HIGH/LOW/TOGGLE/DATA/RELEASE/OD_DATA |
| CA | 5 | counter action: counter, none/RELOAD/DEC (/INC, 1.5) |
| DA | 4 | channel, none/LOAD/SHIFT/PUSH |
| DELAY | 16 | timed rows only |

`DATA` drives the shift register's end bit as it was before the firing. `OD_DATA` releases the pin for a 1 and drives low for a 0 (open drain). `SHIFT` shifts by one and fills from the channel's configured input pin. A row with `LOAD` (pop the TX FIFO) is enabled only while that FIFO holds data, so the FIFO acts as a counting place. `PUSH` never blocks; a full RX FIFO sets a sticky overrun flag.

### 1.3 Semantics per clock

1. **Enabled(t)**: every IN place marked, test arcs satisfied, all guards true. Pins pass a two-flop synchroniser; edges compare the last two samples.
2. **Ready(t)**: each row has an age counter. If enabled and age == DELAY, the row is ready and age clears. If enabled and age < DELAY, age increments. If not enabled, age clears. So a row fires on its (DELAY+1)th consecutive enabled clock. A guard that drops restarts the wait. This gives glitch filters and clock stretching in one row. Edge guards require DELAY = 0 (assembler enforces).
3. **Conflict**: a ready row is blocked if any lower-numbered ready row shares an IN place. Lower index wins. A blocked row still blocks: one prefix-OR per place, no ripple.
4. **Step**: all ready, unblocked rows fire together (a maximal step under that rule). `M' = (M & ~consumed) | produced`.
5. **Faults** (sticky, readable, optional halt): `OVERFLOW` if a token arrives at a place that keeps one; `PINCLASH` if two firing rows act on one pin (lower index wins).

Pin changes appear on the clock after firing. Pin-in to pin-out latency is fixed at 2 clocks, from the edge that samples the input to the edge that changes the output. That is 3 edges if you count the sampling edge.

### 1.3b Lean variant

Same sizes, row format, registers and rules as 1.3, except two places that only matter when a net breaks the rules. Presets `spec-lean`, `mid-lean`, `big-lean` (`lean = true` in hw/src/config.ml and sw/petri/config.py).

1. **Pins.** Each acting pin-action slot (PA0 or PA1 of a firing row, mode not 0) gives a 3-bit code: HIGH 1, LOW 2, TOGGLE 3, RELEASE 5, DATA 1 if the bit is 1 else 2, OD_DATA 6 if the bit is 1 else 2, mode 7 gives 0. A pin takes the bitwise OR of the codes of all slots acting on it this clock, then applies it: 0 and 4 keep; 1 out=1, oe=1; 2 out=0, oe=1; 3 out flips, oe=1; 5 oe=0, out kept; 6 and 7 out=0, oe=0. With one acting slot this is exactly the 1.3 result. With two or more, `PINCLASH` is set as in 1.3 (PA0 and PA1 of one row count; mode 7 counts). Example: HIGH and LOW together give 3, so the pin toggles.
2. **Tokens.** Marking update unchanged, `M' = (M & ~consumed) | produced`. `OVERFLOW` is set only when a token is produced into a place that is marked and not consumed this clock. Lean does **not** flag two firing rows producing into the same place when that place is empty (or consumed) this clock: the place gets one token and nothing is raised. A cheap detector for that case costs as much as the full check, so it was dropped.

pncheck searches every state of its abstraction for a `PINCLASH` or an `OVERFLOW` (1-safety, which covers both producer cases). This version has known false PASSes: a place named twice in a set on a `mutex` line, a counter named `C0` to `C7`, and text hidden after an unusual line break. On a net that truly has neither fault, lean and full behave the same clock for clock (tested: sw/tests/test_lean.py, `hw/test/cosim.py --nets`). Area: notes/LEAN.md.

### 1.4 Pins and host

Engine pins 0-7 are `uio` (with output enable), 8-14 are `uo_out[6:0]`; inputs 8-15 read `ui_in`. Host SPI: `ui_in[4]` CS_N, `ui_in[5]` SCK, `ui_in[6]` MOSI, `uo_out[7]` MISO; mode 0, command byte `{R/W, addr[6:0]}`, then 16-bit words with auto-increment, SCK at most clk/8.

| Addr | Register |
|---|---|
| 0x01 | CTRL: RUN, STEP (advance one clock), HALT_ON_FAULT, CLR_FAULT |
| 0x02 | STATUS: faults, FIFO flags |
| 0x03-08 | MARK (read; write when stopped), TOKEN_SET, TOKEN_CLR (inject or remove tokens while running) |
| 0x09-0B | PIN_OUT, PIN_OE, PIN_IN |
| 0x0C-13 | counters 0-7: reload (write), value (read) |
| 0x14-1B | D0_CFG, D0_FIFO, then the same for D1 to D3 (FIFO ports stream) |
| 0x20-21 | ROW_SEL, ROW_DATA (streams nine words per row) |
| 0x22-24 | FIRED: sticky bit per row since last read |
| 0x25 | FAULT_INFO (1.5) |
| 0x26-27, 0x28-2A | BP_PLACE, BP_ROW (1.5) |
| 0x79-0x7E | build sizes, read only: counters (high byte) and channels (low byte), timed rows, rows, places, FIFO depth, words per row |
| 0x7F | ID, read only: 0x5043 |

A full load is 40 x 9 words: about 1 ms at 6.25 MHz `SCK`. The host library's default of 250 kHz takes about 25 ms. Reset clears RUN and the marking.

### 1.5 Features (presets `feat`, `feat-lean`, `feat-safe`)

The finished design is `feat-safe`: 40 rows, 24 of them timed, the lean rules of 1.3b, and every switch below on.

Five additions, each a Config switch that defaults off (`bridge`, `fault_capture`, `breakpoint`, `ctr_inc`, `start_high` in sw/petri/config.py and hw/src/config.ml). Off, the chip is exactly 1.3: every existing preset's image, registers and Verilog are unchanged. Preset `feat` is the default size of notes/AREA.md (32 places, 44 rows, 28 timed) with 8 counters, 4 channels, FIFO depth 4 and every switch on; `feat-lean` adds 1.3b, as an AI agent recommended. `feat-safe` is `feat-lean` with 40 rows, 24 of them timed. With 8 counters and 4 channels the row is 122 bits, still nine words. On 23 Dec the AI agents chose the options marked *AI decision*, under the owner's rule to take the recommended one. Area: notes/FEATURES.md.

1. **Channel bridge** (`bridge`). D_CFG bit 5. When set on channel k, a row's `PUSH` on k writes k's shift register into the TX FIFO of the partner channel k^1 (pairs 0-1, 2-3) instead of k's own RX FIFO. The partner pops with `LOAD` as usual, so a receiving net feeds a sending net with no host traffic; the FIFO between them is a counting place. Rules, all *AI decision*: `PUSH` still never blocks; if the partner FIFO is full (after a `LOAD` pop on that clock, which goes first) the byte is dropped and k's overrun flag is set. A host D_FIFO write to the partner on the same clock as a bridged push is dropped. A channel with no partner (odd K) ignores the bit. Fixed pairs, not a free partner index (saves 2 config bits per channel). `chan D0 = 0 in RX lsb bridge` in the net text.
2. **First-fault capture** (`fault_capture`). Read-only `FAULT_INFO`: bit 15 valid, bits 14..12 the kinds raised on that clock (12 OVERFLOW, 13 PINCLASH, 14 RX/bridge overrun), bits 7..0 *where*. It is written on the first engine clock that raises any of these while valid is 0, and then holds until `CLR_FAULT` (a fault on the clearing clock is lost, as for STATUS). *Where* is, in this order: for OVERFLOW the lowest place that overflowed (a token produced into a place that is marked and not consumed, or, full rules only, produced by two firing rows); for PINCLASH the lowest clashing pin; for overrun the lowest channel whose `PUSH` was dropped. The rows involved follow from the assembler's symbol table (the rows that produce into that place, act on that pin, or push that channel) and FIRED. *AI decision* (23 Dec, area): it names a place, pin or channel and not a row. A row index needs per-row R x P and 2R x 16 detection, about 30k um2 (est.) against about 2k for this; notes/FEATURES.md. Overrun counts as a captured kind (it does not set STATUS bits 0-1 or halt).
3. **Breakpoint** (`breakpoint`). `BP_PLACE` (one bit per place) and `BP_ROW` (one bit per row), read/write, reset 0. On an engine clock (RUN or STEP) where a firing row produces a token into a masked place, or a masked row fires, that step happens and RUN clears at the same edge, like HALT_ON_FAULT; STATUS bit 3 (BREAK) is set until `CLR_FAULT`. Host `TOKEN_SET` does not trigger it. A CTRL write at the same edge wins (RUN=1 resumes). *AI decision*: "becomes marked" means "a token is produced into it", so a self-loop on a masked place breaks every time it fires.
4. **Counter INC** (`ctr_inc`). `CA` mode 3, reserved (no action) in 1.3, becomes INC: value + 1, wrapping at 2^8. `inc C` in the net text. Lowest firing row wins among rows acting on one counter, as for RELOAD and DEC.
5. **Sizes.** 8 counters, 4 channels, FIFO depth 4: no new rules, only the `feat` sizes. Registers move: with K = 4 and C = 8 (P 32, R 44), ROW_SEL is at 0x20, ROW_DATA 0x21, FIRED 0x22-0x24, then `FAULT_INFO` 0x25, `BP_PLACE` 0x26-0x27, `BP_ROW` 0x28-0x2A (`regmap(cfg)`; the new registers exist only when their switch is on, after FIRED).

6. **Start-high option** (`start_high`). `ui_in[7]` sets the level pins 8-14 (`uo_out[6:0]`) have after reset: high gives `PIN_OUT` = 0x7F00, low gives 0. The pads follow `ui_in[7]` while reset is held; the first clock out of reset writes `PIN_OUT`, and the pads are held one clock longer, so the level has no dip at release. Asserting reset while these pins are already high can give a brief low pulse. Hold `ui_in[7]` steady until 5 clocks after `rst_n` rises; after that it is only input pin 15. Added on 23 Dec 2026, after preparing the blind round showed that two of its tests (`spi`, `wiegand`) need lines that are high from the first clock.

### 1.6 Area

Estimates of 23 Dec, made before the first synthesis; cell areas from memory (flop about 49 um2, NAND2 about 7 um2).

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
| UART RX | 5 | 8 | 3 |
| SPI mode 0 controller | 5 | 7 | 3 |
| I2C controller (write, stretch, ACK) | 13 | 16 | 13 |
| WS2812 | 7 | 10 | 5 |
| Two senders, one wire | 7 | 8 | 6 |

**UART TX.** `IDLE -> DATA` on LOAD: pin LOW, reload 8. `DATA -> DATA` after B while n != 0: pin DATA, SHIFT, DEC. `DATA -> STOP` after B at n == 0: pin HIGH. `STOP -> IDLE` after B.

**UART RX.** `IDLE -> START` on RX fall. `START -> BITS` once RX has stayed low B/2 clocks; `START -> IDLE` if RX goes high (glitch reject). Then a self-loop every B (SHIFT, DEC) and a stop check that does PUSH or marks `FRAME_ERR`.

**SPI.** `LO -> HI` after H: SCK high, SHIFT (samples MISO), DEC. `HI -> LO` after H: SCK low, MOSI DATA. `HI -> DONE` at n == 0: PUSH. `DONE` loads the next byte, or raises CS on TX empty. The byte gap is two clocks longer than a bit.

**I2C.** Per bit: `LO -> SET` SDA OD_DATA; `SET -> RISE` SCL RELEASE; `RISE -> LO` guarded "SCL high", delay 2Q: SCL low, SHIFT, DEC. That row is clock stretching: the delay runs only while the target lets SCL be high. ACK: the controller releases SDA; the ACK row needs SCL high and SDA low for 2Q; the NACK row needs SDA high and marks `ERR`. The START row has an inhibitor arc on `ERR`, so the controller stays off the bus until the host clears that token.  Reads add about 3 places and 5 rows.

**WS2812.** `NEXT` branches on the data bit to `H0` or `H1` (pin HIGH, SHIFT, DEC); timed rows drop the line and return through `L0`/`L1`. At n == 0 a self-loop on `NEXT` loads the next byte (one extra clock per byte, inside tolerance). TX empty leads to the 280 us reset. Limit: no packet RAM, so the host must refill the 4-deep FIFO (one byte per 10 us).

**Two senders.** Two UART TX nets on one pin. Each start row also consumes `BUS_FREE`; each stop row returns it. If both are ready on one clock the lower row wins. The checker proves the two senders' `DATA`/`STOP` places are never marked together.

**Fit (estimate of 23 Dec for 48 rows, 2 channels and 4 counters):** UART TX + RX, SPI and I2C together use 25 of 32 places, 32 of 48 rows, 22 of 32 timed rows. But there are only 2 channels and 4 counters, so two of the four move data at once unless a net unrolls its bits into places. This is the real concurrency limit.

## 3. Tooling

- **Net format** (`.pn`, text): `place`, `pin`, `chan`, `counter` declarations, then rows such as `RISE -> LO when SCL high after 2Q do SCL low, shift D0, dec C0`. `mutex {A.DATA A.STOP} {B.DATA B.STOP}` states properties. Several nets link into one image.
- **Assembler** (`sw/petri/asm.py`): emits the row words and register writes and a Graphviz picture. Rejects edge guards with a delay and over-budget nets.
- **Model** (`sw/petri/model.py`): Python, one call per clock, the executable form of section 1.3.
- **Checker** (`sw/petri/pncheck.py`): explicit breadth-first reachability over (marking, counters), with pins, data bits and FIFO state left free. Timing and priority only remove behaviour, so safety results are sound for the chip: 1-safety (no `OVERFLOW`), no `PINCLASH`, no two rows acting on one counter or one channel at one edge, declared mutexes. It also reports dead markings. **Limits:** the abstraction can raise false alarms; "waits forever on a pin" depends on the outside world and is reported as a wait, not a deadlock; timing properties are not checked here; the search stops at 10^7 states and then says `INCOMPLETE`. The four-protocol image, `nets/four.pn`, has 190,608 states.
- **Viewer**: STEP mode plus MARK reads give a token-by-token animation beside the pin waveform, exact in clocks.

## 4. RTL in Hardcaml, and verification

**Language.** Owner decision: RTL is written in Hardcaml (OCaml), generating Verilog.

**Modules** (`hw/`, `I`/`O` interfaces via `ppx_hardcaml`): `Config` (functor over places, rows, timed rows; the 4x2 is the same code), `Row` (enable, age, ready; `Signal` combinators), `Step` (conflict and marking update over a list of rows), `Pins`, `Channel`, `Spi_host` and `Regs` (`Always` state machines), `Top`.

**Verilog.** `make verilog` runs `Rtl.print` and writes `src/petrichip_core.v`; a hand-written `src/tt_um_petrichip.v` holds the `tt_um_*` wrapper. The generated file is committed, so the Tiny Tapeout flow needs no OCaml. CI regenerates it and fails on any diff.

**Tests.**
1. Hardcaml `Cyclesim` expect tests, one per semantic rule.
2. cocotb on the generated Verilog: every net in section 2 against the Python model, compared every clock, plus random nets.
3. SymbiYosys on the generated Verilog with a free configuration: a row fires exactly on its (DELAY+1)th enabled clock; the marking update equals the formula; no blocked row fires; fault flags are exact.
4. Gate-level simulation of the worked nets from the first harden on.
5. Tiny Tapeout harden and precheck.

## 5. Original plan and gates (23 Dec)

| Dates | Work | Gate |
|---|---|---|
| 23-24 Dec | opam, OCaml 5, hardcaml, ppx_hardcaml on macOS; a counter to Verilog, through yosys and a TT harden | **G0.** Fails by end of 24 Dec: write plain Verilog instead |
| 25-29 Dec | Python model, assembler, UART and SPI nets; `Row`/`Step` RTL; first synthesis | **G1** 29 Dec: area known. Over budget after the three fallbacks: stop |
| 30 Dec-4 Jan | Full RTL, SPI host, lockstep cocotb, all six nets, checker | **G2** 4 Jan: six nets pass on RTL, 50 MHz timing closes |
| 5-9 Jan | Formal, gate-level, harden, precheck, four-at-once demo | **G3** 9 Jan: precheck and gate-level clean |
| 10-13 Jan | Write-up, viewer, freeze 13 Jan | |

The plan was to stop if G1 or G3 failed.

## 6. Prior art

Petrify and Workcraft synthesise asynchronous controllers from signal transition graphs at design time. Many papers map Petri nets to FPGA logic, one flop per place. PLCs run net-like programs (Grafcet/SFC, IEC 61131-3). Time Petri nets (Merlin) and their checkers (TINA, Romeo) cover the timed theory; inhibitor arcs and priorities are textbook. Processors that load a net as data already exist on FPGAs. The one by [Ventre, Micolini and Daniele (CACIC 2020)](https://sedici.unlp.edu.ar/handle/10915/114087) stores the net as matrices that form its program, with inhibitor arcs and time windows. Its authors published an earlier one for ordinary nets in 2017. So loading a net into finished hardware is not what PetriChip adds. Here every ready, unblocked row fires in one clock, rows act on pins and shift registers for wire protocols, and the target is an ASIC. Each net can be checked before it is loaded. We have not found a taped-out chip of this kind, and have not searched well enough to claim there is none.

