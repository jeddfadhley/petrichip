# PetriChip reference manual

DRAFT, 23 Dec 2026. Not public until the owner has read it.

This manual is meant to be enough to write a working net with no other document. Every fact in it was taken from `SPEC.md`, `sw/petri/netfmt.md`, `sw/petri/model.py`, `sw/petri/asm.py`, `sw/petri/pncheck.py` and `hw/src`. Every example marked *checked* is run by `drafts/check_manual.py` through the assembler, the model and `pncheck` on both tape-out candidate presets. Where the sources disagree, the case is listed in `drafts/DISCREPANCIES.md` and this manual says which behaviour it describes.

**Status.** Everything here is simulation: the Python model, and the generated hardware description compared with it. No chip and no FPGA run exists. The shipped build has passed layout, the precheck and its gate-level tests, all of which are software checks too.

## 0. The whole idea on one page

- A **place** is one bit. It holds one **token** or it is empty.
- The **marking** is the set of places that hold a token.
- A **row** (a Petri-net transition) is one rule. It takes a token from each of its IN places and puts a token in each of its OUT places.
- A row can also have conditions (a pin level or edge, a counter, a data bit, another place) and a wait in clocks.
- A row can also act: change up to two pins, change one counter, move data on one channel.
- **Every row is evaluated on every clock.** There is no program counter. Several protocols run side by side as separate groups of rows.
- When two rows want the same token on the same clock, the row in the lower-numbered slot wins.
- A host computer loads the net over SPI, sets `RUN`, and feeds bytes through small FIFOs.
- A checker, `pncheck`, searches every marking a net can reach before you load it.

You write a net as text (`.pn`), assemble it to a config image, simulate it on the clock-exact Python model, and check it with `pncheck`.

## 1. Sizes

The chip is built from one generator with size parameters. The preset that ships is `feat-safe`. The larger `feat-lean` (44 rows) exists in simulation and has no finished layout.

| Item | `feat-safe` | `feat-lean` | Notes |
|---|---|---|---|
| Places | 32 | 32 | indices 0-31 |
| Rows | 40 | 44 | slots 0-39 or 0-43 |
| Timed rows | 24 | 28 | slots 0-23 or 0-27: these have a DELAY and an age counter |
| Immediate rows | 16 | 16 | slots 24-39 or 28-43: no DELAY |
| Counters | 8 | 8 | 8 bits each, each with an 8-bit reload register |
| Channels | 4 | 4 | each: 8-bit shift register, TX FIFO, RX FIFO |
| FIFO depth | 4 | 4 | bytes, for every TX and every RX FIFO |
| DELAY | 16 bits | 16 bits | 0 to 65,535 |
| Pins | 16 | 16 | section 5 |
| Words per row | 9 | 9 | 16-bit words |
| Pin rule | lean | lean | section 3.6 |
| Features | all | all | channel bridge, FAULT_INFO, breakpoint, counter INC |

**Write for `feat-safe`.** A net that fits `feat-safe` fits `feat-lean` unchanged, apart from immediate rows moving from slots 24-39 to 28-43. Use `@slot` only when you must (section 8.6).

Other presets exist in `sw/petri/config.py` for tests and comparisons: `spec` (32 places, 48 rows, 32 timed, 4 counters, 2 channels, FIFO depth 8, no features, full pin rule), `4x2`, `mid`, `big` and their `-lean` forms, and `feat` (the sizes of `feat-lean` with the full pin rule). The command-line `pncheck` still uses `spec`: see section 9.3.

**Clock.** The design target is 50 MHz, so one clock is 20 ns. The shipped layout meets it at the slow corner (1.08 V, 125 °C). Every time in this manual is in clocks. Put every clock-dependent number in a `const` so it can be recomputed.

## 2. What a row holds

| Field | How many per row | Meaning |
|---|---|---|
| IN | any set of places, at least one | Every IN place must hold a token. Firing takes them. |
| OUT | any set of places, may be empty | Firing puts a token in each. |
| Test arc | at most 2 | A **read arc** needs a place marked and leaves the token. An **inhibitor arc** needs a place empty. |
| Pin guard | at most 2 | A pin is `high`, `low`, or has just made a `rise` or a `fall`. |
| Counter guard | at most 1 | A counter is `== 0` or `!= 0`. |
| Data guard | at most 1 | The channel's end bit is 1, or is 0, or its TX FIFO is empty. |
| Pin action | at most 2 | `high`, `low`, `toggle`, `release`, `data`, `od`. |
| Counter action | at most 1 | `reload`, `dec` or `inc`. |
| Data action | at most 1 | `load`, `shift` or `push`. |
| DELAY | 1, timed slots only | Clocks to wait while enabled. |

Rules that follow from the row format:

- A row has **one channel field**. Its data guard, its data action and its `data`/`od` pin actions all use that one channel. Naming two channels in one row is an assembler error.
- The counter guard and the counter action have separate counter fields. One row may test counter `a` and change counter `b`.
- A row with no IN place never fires. The assembler accepts it without a warning, so check your arrows.
- A place may be in both IN and OUT of one row. `DATA -> DATA` keeps the token and is the normal way to write a loop.

## 3. What happens on each clock

Notation used in the whole manual:

- **Edge k** is the k-th rising clock edge after the net starts, counting from 0. On the model it is the k-th call of `m.step()`.
- Everything a row decides at edge k uses the register values from **before** edge k. Then every register changes at once.
- "After edge k" means the values that the next edge will see.

The engine takes a step at an edge when `RUN` is set, or once after a `STEP` write. When it does not step, the marking, ages, counters, channels and pins hold. The pin synchroniser (section 5.2) runs on every clock regardless.

### 3.1 Enabled

A row is **enabled** at an edge when all of these hold.

1. It has at least one IN place and every IN place is marked.
2. Every read arc's place is marked. Every inhibitor arc's place is empty.
3. Every pin guard is true on the synchronised pin values (section 5.2).
4. Its counter guard is true for the counter's current value.
5. Its data guard is true for the channel's current end bit or TX FIFO.
6. If its data action is `load`, the channel's TX FIFO holds at least one byte.

Rule 6 makes a TX FIFO act as a place that counts bytes. A `load` row waits for a byte with no extra guard.

### 3.2 Ready, and the age counter

A row in an immediate slot is **ready** whenever it is enabled.

A row in a timed slot has an **age**, 16 bits, starting at 0.

| At this edge the row is | Then |
|---|---|
| enabled, and age equals DELAY | the row is **ready**. Age returns to 0. |
| enabled, and age is below DELAY | not ready. Age goes up by one. |
| not enabled | not ready. Age returns to 0. |

Consequences, all exact:

- **`after N` fires on the (N+1)th consecutive enabled edge.** A row with DELAY 0 behaves like an immediate row.
- If a token arrives in place `P` at edge k, a row `P -> ... after N` fires at edge k+N+1. With N = 0 that is edge k+1.
- **A self-loop `P -> P after N` repeats every N+1 clocks.** For a period of `B` clocks write `after B-1`.
- If any condition drops for even one edge, the age returns to 0 and the full wait starts again. This gives glitch filters and clock stretching (sections 10.3 and 10.5).
- A ready row's age returns to 0 even if a lower row blocks it (3.3). It then waits N+1 edges again.
- A self-loop on another row does not disturb the wait. If `P -> P` (immediate) fires while `P -> Q after N` is counting, `P` stays marked across the edge and the age keeps counting.
- Ages only move at edges where the engine steps.

### 3.3 Conflict: the lower slot wins

Two ready rows **conflict** when they share an IN place.

A ready row fires unless some lower-numbered **ready** row shares one of its IN places. A blocked row still blocks the rows above it.

- Rows that share no IN place never block each other. Separate nets cannot slow each other down.
- Test arcs do not count. Two rows that only *read* the same place can both fire.
- With automatic slot placement, every row with `after N` (N at least 1) sits in a lower slot than every row without one. So a timed row beats an immediate row in a tie. Section 8.6 has the details.

### 3.4 Step

All ready, unblocked rows fire at the same edge.

```
new marking = (old marking, minus the IN places of every fired row) plus the OUT places of every fired row
```

A token put in a place at edge k is seen by rows at edge k+1. A chain of immediate rows moves one hop per clock.

### 3.5 Actions

All actions of a firing row use values from before the edge.

**Pin actions.** Each pin has an output bit and a drive-enable bit.

| Action | Output bit | Drive |
|---|---|---|
| `PIN high` | 1 | on |
| `PIN low` | 0 | on |
| `PIN toggle` | inverted | on |
| `PIN data CH` | CH's end bit | on |
| `PIN release` | kept | off |
| `PIN od CH` | 0 | off if CH's end bit is 1, on if it is 0 |

`od` is open drain: the pin floats for a one and pulls low for a zero. The new output bit and drive bit are in place after the firing edge.

**Counter actions.** `reload` copies the reload register into the counter. `dec` subtracts one and wraps from 0 to 255. `inc` adds one and wraps from 255 to 0. Counters are 0 after reset, so reload before you count down.

**Data actions.**

| Action | Effect |
|---|---|
| `load CH` | pops one byte from CH's TX FIFO into the shift register |
| `shift CH` | moves the register one bit and fills the free end from CH's input pin (synchronised value) |
| `push CH` | copies the register into CH's RX FIFO. If that FIFO is full the byte is dropped and CH's sticky overrun flag is set. With the bridge option it goes to another channel instead (section 7.3). |

`push` never blocks a row.

The **end bit** is the bit a `data` or `od` action sends and a `bit1`/`bit0` guard tests.

| Channel order | End bit | `shift` moves | `shift` fills |
|---|---|---|---|
| `lsb` | bit 0 | right | bit 7 |
| `msb` | bit 7 | left | bit 0 |

Because actions use old values:

- `PIN data CH, shift CH` in one row sends the bit from before the shift. This is the normal "send a bit and move on" row.
- `load CH, PIN data CH` in one row sends the **old** register's end bit, not the new byte's. Send the first bit one hop later.

**When several firing rows touch one resource at one edge:**

| Resource | Result | Flag | Checked by `pncheck` |
|---|---|---|---|
| Pin | lean presets: section 3.6. Full presets: the lowest slot's action. | `PINCLASH` | yes |
| Counter | only the lowest firing row's action happens | none | yes |
| Channel | only the lowest firing row's data action happens | none | **no** |
| Place, two rows produce into it | one token | lean: none. Full: `OVERFLOW`. | yes |

Two rows that could `load`, `shift` or `push` one channel at the same edge lose data silently. `pncheck` reports this as "channel-action exclusion". Give them a shared IN place so they cannot fire together.

### 3.6 Faults, and the lean rule

Both feature presets are **lean**: two rarely-used error paths are simpler than in the full rule. On any net that passes `pncheck` the two rules give the same result on every clock.

| Fault | Set when (lean presets) | Extra case on full presets |
|---|---|---|
| `OVERFLOW` | a firing row puts a token in a place that is marked and not consumed at that edge | also when two firing rows produce into one place |
| `PINCLASH` | two or more pin-action slots act on one pin at one edge. The two slots of one row count. | same |

A token that lands on a kept token is lost: the place still holds one token.

Faults are sticky bits in `STATUS`. The step that raised a fault still happens. With `HALT_ON_FAULT` set, `RUN` clears at that same edge. `CLR_FAULT` clears them. A fault raised at the same edge as the clearing write is lost.

**Lean pin clash.** On a lean preset, when two or more slots act on one pin at one edge, the pin gets the bitwise OR of their 3-bit codes.

| Slot's action | Code |
|---|---|
| `high`, or `data` with bit 1 | 1 |
| `low`, or `data`/`od` with bit 0 | 2 |
| `toggle` | 3 |
| `release` | 5 |
| `od` with bit 1 | 6 |

| ORed code | Pin result |
|---|---|
| 0, 4 | unchanged |
| 1 | output 1, drive on |
| 2 | output 0, drive on |
| 3 | output inverted, drive on |
| 5 | drive off, output kept |
| 6, 7 | output 0, drive off |

So `high` and `low` together toggle the pin. With one slot acting the result is exactly the table in 3.5. Do not rely on clash results: make clashes impossible and let `pncheck` prove it.

**RX overrun** is a separate sticky flag per channel. It never halts the engine.

## 4. Timing rules to remember

1. `after N` fires on the (N+1)th enabled edge in a row. A loop with `after N` has period N+1.
2. A token produced at edge k is visible at edge k+1.
3. A pin action at edge k changes the pin registers at edge k. The pad shows the new level during the clock after edge k.
4. A pin guard at edge k sees the level the pad had at edge k-2.
5. So **pin in to pin out is fixed**: a level sampled at edge k can change an output at edge k+2. Seen from outside this is 2 to 3 clock periods, because the input may change anywhere in the clock before edge k.
6. A `shift` at edge k samples the level the input pad had at edge k-2.
7. A net that reads back a pin it drives (pins 0-7) sees its own change three edges later: drive at edge k, guard true at edge k+3 at the earliest.
8. Edge guards are true for exactly one edge per transition. They need DELAY 0, and the assembler enforces it.
9. A pulse shorter than one clock on an input can be missed entirely.

*Checked example* `blink`: a self-loop with `after 3` fires at edges 3, 7, 11, 15. The period is 4.

<!-- example: blink -->
```
place A*
pin LED = 8 low
A -> A after 3 do LED toggle
```

*Checked example* `echo`: the input goes high in the clock before edge 3. The first row fires at edge 5 and the output is high after edge 5.

<!-- example: echo -->
```
place OFF* ON
pin IN = 9
pin OUT = 8 low
OFF -> ON  when IN high do OUT high
ON  -> OFF when IN low  do OUT low
```

## 5. Pins

### 5.1 The sixteen engine pins

| Engine pin | Output pad | Input pad |
|---|---|---|
| 0-7 | `uio[i]`, driven only while its drive bit is on | the same pad, `uio[i]` |
| 8-14 | `uo_out[i-8]`, **always driven** with the output bit | a different pad, `ui_in[i-8]` |
| 15 | none | `ui_in[7]` |

- Pins 0-7 are true bidirectional pads. Use them for open-drain buses, with external pull-up resistors, and for anything a net must read back.
- On pins 8-14 the output and the input are **different wires**. A guard on pin 9 reads `ui_in[1]`. An action on pin 9 drives `uo_out[1]`. `release` and `od` cannot float these pads: the pad keeps driving the output bit.
- Pin 15 is input only.
- Engine inputs 12, 13 and 14 are also the host SPI's `CS_N`, `SCK` and `MOSI`. A net that reads them sees host traffic. Use them as protocol inputs only if the host stays silent while the net runs. Pin 15, pins 8-11 and pins 0-7 are free.
- `uo_out[7]` is the host's `MISO`.
- You may give one pin index two names, such as `pin BTN = 9` and `pin LAMP = 9` for the input and output pads of pin 9. The initial level belongs to the output.

### 5.2 Synchroniser

Each input pad passes two flip-flops, then a third that remembers the previous sample. They run on every clock, even when the engine is stopped.

- `high`, `low` and `shift` read the second flip-flop.
- `rise` means the second is 1 and the third is 0. `fall` is the reverse.
- A level sampled from the pad at edge k is what guards see at edge k+2.

### 5.3 Start-up levels

After reset every pin has drive off, so pins 0-7 float. Output bits are 0, except that pins 8-14 can start at 1 (below).

A `pin` line sets the level the pin has from the moment the net is loaded:

| Keyword | Output bit | Drive |
|---|---|---|
| `z` (default) | 0 | off |
| `high` | 1 | on |
| `low` | 0 | on |
| `z1` | 1 | off |

**Starting pins 8-14 high.** `uo_out[6:0]` are always driven, so they have a level before any net is loaded, and a load takes tens of thousands of clocks. `ui_in[7]` chooses that level for all seven:

- Held high through reset, they start high: the idle level of a UART transmit line.
- Held low, they start low.

Keep `ui_in[7]` steady from the start of reset until 5 clocks after `rst_n` rises. The pads follow it while reset is held and keep the level after release, with no dip. If you reset a running chip whose pins are already high, they may pulse low for a moment as reset begins. Watch for a line that idles high on input 15: it makes all seven outputs start high until a net is loaded. From then on `PIN_OUT` reads `0x7F00` or 0 and `ui_in[7]` is the ordinary input pin 15. To mix levels, start high and make a write to `PIN_OUT` the first host access: it lands about 200 clocks after reset, with `SCK` at one eighth of the clock.

A host write to `PIN_OUT` or `PIN_OE` replaces the whole register, and a firing row's action on a pin at the same edge wins for that pin.

## 6. Counters

Eight 8-bit counters. Guards compare with zero and nothing else.

- `counter n = 0 reload 8` names counter 0 and sets its reload register to 8.
- The value is 0 after reset. Loading a net sets the reload register, not the value. A row must `reload` before the value means anything.
- The guard reads the value from before the edge.

**Counting N things down.** One row does `reload n` with reload value N. The loop row has `when n != 0 ... do dec n`. The exit row has `when n == 0`. The loop row fires exactly N times, then the exit row fires.

**Counting up** with `inc`. Reload with 256-N and use `inc`: the counter reaches 0 after N increments. Or use a counter as a pool of credits: one row does `inc`, another has `when c != 0 ... do dec c` (section 10.7).

Two rows that act on one counter at one edge: only the lowest slot's action happens, with no fault. `pncheck` reports this as "counter-action exclusion". Give such rows a shared IN place.

## 7. Channels and FIFOs

### 7.1 What a channel is

A channel is one 8-bit shift register between two FIFOs, each 4 bytes deep.

```
host --write--> [TX FIFO] --load--> [shift register] --push--> [RX FIFO] --read--> host
                                      |          ^
                              data/od to a pin   shift in from the input pin
```

```
chan D0 = 0 in SDA msb
```

| Part | Meaning |
|---|---|
| `D0` | the name |
| `= 0` | channel index 0-3 |
| `in SDA` | the pin `shift` samples. Without `in`, pin 0. The pin must be declared earlier in the text. |
| `lsb` or `msb` | which end is sent and tested. Default `lsb`. |
| `bridge` | section 7.3 |

Channels are 8 bits wide. Shorter or longer frames are built with the counter: shift the number of bits you need.

### 7.2 FIFO rules

- The host pushes bytes into a TX FIFO by writing `D<k>_FIFO`. A write to a full FIFO is dropped.
- The host pops bytes from an RX FIFO by reading `D<k>_FIFO`. Reading an empty FIFO returns 0.
- A `load` row is enabled only while the TX FIFO has a byte (3.1 rule 6).
- The data guard `CH empty` is true while the TX FIFO is empty. Use it for "no more bytes, so finish".
- `CH empty` cannot tell the end of a message from a host that is late with the next byte, or from two messages pushed back to back. If the protocol marks where a message ends, send the length first and count the bytes.
- TX FIFO, same edge: a row's `load` pops before a host write pushes. A full FIFO accepts the write if a `load` pops at that edge.
- RX FIFO, same edge: a row's `push` comes before the host's pop. A `push` into a full FIFO is dropped even if the host reads at that edge.
- Only 4 bytes are buffered each way. A fast protocol needs a host that keeps up, or the bridge.
- Reset empties the FIFOs. Loading a net does not (section 9.5).

Two rows that `load` one FIFO can both be enabled by a single byte. Give them a shared IN place so one wins.

### 7.3 Channel bridge

`chan D0 = 0 in URX lsb bridge` sets the bridge bit on channel 0.

When channel k is bridged, a row's `push` on k writes k's shift register into the **TX FIFO of the partner channel** instead of k's own RX FIFO. Partners are fixed pairs: 0 with 1, 2 with 3.

- The partner pops the byte with `load` as usual. So one net can feed another with no host traffic.
- If the partner's TX FIFO is full the byte is dropped and **k's** overrun flag is set. A `load` by the partner at the same edge goes first and makes room.
- A host write to the partner's `D_FIFO` at the same edge as a bridged push is dropped.
- The byte value is kept. Bit order on the wire is each channel's own `lsb`/`msb`.

## 8. The `.pn` language

### 8.1 Lines

One statement per line. `#` starts a comment, also after a statement. Blank lines are ignored.

Names match `[A-Za-z_][A-Za-z0-9_.]*`. Do not name anything `when`, `after`, `do`, `and`, `not`, `net`, `place`, `pin`, `chan`, `counter`, `const`, `mutex`, `home`, `terminal`, `high`, `low`, `rise`, `fall`, `toggle`, `release`, `data`, `od`, `bit1`, `bit0`, `empty`, `reload`, `dec`, `inc`, `load`, `shift` or `push`.

### 8.2 Declarations

```
const B = 434                 # integer constant; an expression is allowed
net uart_tx                   # names declared below are local to uart_tx
place IDLE* DATA STOP         # places; * marks a place that starts with a token
pin UTX = 8 high              # engine pin 0-15, then optional z | high | low | z1
chan D0 = 0 in UTX lsb        # channel 0-3, options: in PIN, lsb | msb, bridge
counter n = 0 reload 8        # counter 0-7; "= 0" may be left out; reload 0-255
mutex {A.DATA A.STOP} {B.DATA B.STOP}   # checker property (section 9.3)
home {IDLE}                             # checker property
terminal {DONE OK} {DONE FAILED}        # checker property
```

- Places get indices in the order they are declared, across the whole text.
- `counter n reload 8` with no index takes the lowest free counter.
- Constants, pins and channels must be declared **above** the declaration lines that use them. Rows may use anything declared anywhere in the text.
- `mutex`, `home` and `terminal` cost no hardware. They are read by `pncheck` only.

### 8.3 Rows

```
[@slot] INS -> OUTS [when GUARDS] [after EXPR] [do ACTIONS]
```

- `INS` and `OUTS` are place names separated by spaces. Write `-` for an empty OUT side.
- The three clauses may come in any order, each at most once.
- Guards are separated by commas or by the word `and`. Actions are separated by commas.
- Put spaces around `==` and `!=`: `n == 0`, not `n==0`.

| Guard | Meaning | Limit per row |
|---|---|---|
| `P` | read arc: place P is marked | 2 test arcs in total |
| `not P` | inhibitor arc: place P is empty | |
| `PIN high`, `PIN low` | synchronised level | 2 pin guards in total |
| `PIN rise`, `PIN fall` | edge, true for one clock. Not with `after N`, N above 0. | |
| `CTR == 0`, `CTR != 0` | counter guard. Only 0 may be compared. | 1 |
| `CH bit1`, `CH bit0` | CH's end bit | 1 data guard |
| `CH empty` | CH's TX FIFO is empty | |

| Action | Meaning | Limit per row |
|---|---|---|
| `PIN high`, `PIN low`, `PIN toggle`, `PIN release` | section 3.5 | 2 pin actions in total |
| `PIN data CH`, `PIN od CH` | drive CH's end bit, push-pull or open drain | |
| `reload CTR`, `dec CTR`, `inc CTR` | counter action | 1 |
| `load CH`, `shift CH`, `push CH` | data action | 1 |

All channel names in one row must be the same channel.

### 8.4 Expressions

Integers in decimal or `0x` hex, constants, `+ - * /`, unary minus and brackets. `/` rounds down. A number directly before a name multiplies: `2Q` means `2*Q`. That only applies at the start of a token, so constants named `T0H` or `Q2` are fine.

`after EXPR` must give 0 to 65,535. `after 0` is the same as no `after`.

### 8.5 Linking several nets

`net NAME` starts a section. Places, counters and constants declared after it are local and are seen from outside as `NAME.X`. Pins and channels are always global. Text before the first `net` line is global.

Inside a section a plain name is looked up locally, then globally. So nets can share a global place such as a bus token.

Several nets in one text share one image, one set of 32 places and one set of rows. Give each net its own counters and channels by index.

### 8.6 Slots and priority

Slot numbers decide who wins a conflict (3.3) and whose action happens when rows share a counter or channel (3.5).

The assembler places rows in this order:

1. Rows with `@i` go to slot i. A row with `after N`, N at least 1, must be in a timed slot.
2. Rows with `after N`, N at least 1, take the free timed slots from 0 up, in source order.
3. All other rows take the free immediate slots from the bottom up (24 on `feat-safe`, 28 on `feat-lean`), in source order. When those run out they take the remaining free timed slots, lowest first.

So, with no `@`:

- every delayed row outranks every undelayed row,
- among delayed rows, and among undelayed rows, earlier in the source outranks later,
- **but** the 17th and later undelayed rows spill into timed slots and then outrank the first 16. If a net has more than 16 undelayed rows and depends on priority between them, pin those rows with `@`.

An undelayed row in a timed slot behaves exactly like one in an immediate slot.

Prefer nets whose correctness does not depend on priority. `pncheck` ignores priority, so its safety results hold for any slot order.

### 8.7 Assembler errors

The assembler rejects: unknown names, a place declared twice, more than 32 places, more rows than slots, more delayed rows than timed slots, a counter or channel index out of range, two channels in one row, more than 2 test arcs, 2 pin guards or 2 pin actions, a second counter guard, counter action, data guard or data action in one row, an edge guard with a delay, a delay or reload that does not fit, a slot used twice, and `bridge` or `inc` on a preset without that feature.

It does **not** reject: a row with no IN place, two rows that drive one pin, two nets using one counter or channel, or a protocol input on pins 12-14. `pncheck` catches the pin and counter cases.

## 9. Tools: assemble, simulate, check, load

All commands run from the repository root. The tools are plain Python 3 with no dependencies.

### 9.1 Assemble and simulate

*Checked example* `bench`:

<!-- pyexample: bench -->
```python
import sys
sys.path.insert(0, "sw")
from petri import Model, asm, regmap, PRESETS
from petri.pncheck import check_text

cfg = PRESETS["feat-safe"]
text = open("nets/uart_tx.pn").read().replace("const B = 434", "const B = 4")

a = asm.assemble_full(text, cfg)          # raises asm.AsmError with a line number
rep = check_text(text, cfg)               # pncheck on the same preset
print(rep.text())
assert rep.ok

m = Model(cfg)
m.load(a.words)                           # loads the image and sets RUN
rm = regmap(cfg)
m.reg_write(rm["CHAN"] + 2 * 0 + 1, 0x53) # host pushes 0x53 into channel 0's TX FIFO

def pins_in(out, oe, ext):
    """Pad levels for one clock. ext maps a pin to the level the outside drives.
    Pins 0-7: one pad, pulled up, low if the chip or the outside pulls low.
    Pins 8-15: input pads, driven only from outside, 0 if not driven."""
    v = 0
    for p in range(16):
        if p < 8:
            chip_low = (oe >> p & 1) and not (out >> p & 1)
            lv = 0 if (chip_low or ext.get(p) == 0) else 1
        else:
            lv = ext.get(p, 0)
        v |= lv << p
    return v

out, oe = m.pin_out, m.pin_oe
wire = []
for k in range(42):
    r = m.step(pins_in(out, oe, {}))      # edge k
    out, oe = r.pins_out, r.oe
    wire.append(out >> 8 & 1)             # UTX after edge k
    fired = [a.symbols["rows"][i] for i in range(cfg.rows) if r.fired >> i & 1]
    if fired:
        print(k, fired, a.place_names(r.marking), "n =", r.counters[0])
assert r.faults == 0
```

What the model gives you:

| Call | Meaning |
|---|---|
| `asm.assemble_full(text, cfg)` | `.words` (the image), `.rows` (per slot), `.symbols` (`places`, `rows`, `pins`, `counters`, `channels`), `.place_names(mask)`, `.dot()` (Graphviz) |
| `asm.assemble([t1, t2], cfg)` | link several texts into one image |
| `Model(cfg).load(words)` | load at once: sets rows, marking, reloads, channel configs and pins. Clears ages, counters, FIFOs, shift registers, faults. Sets `RUN`. `load(words, run=False)` leaves it stopped. |
| `m.step(pins)` | one clock edge. `pins` is the 16-bit pad input for that clock. |
| `r.fired`, `r.enabled`, `r.ready` | row bit masks for the decisions at this edge |
| `r.marking`, `r.ages`, `r.counters`, `r.pins_out`, `r.oe` | state after this edge |
| `r.channels` | per channel `(shift register, TX list, RX list)` after this edge |
| `r.faults` | sticky: bit 0 `OVERFLOW`, bit 1 `PINCLASH` |
| `m.reg_write(addr, value)` | host write. It lands at the next `m.step()`, after that edge's engine step. |
| `m.reg_read(addr)` | host read of the current state |

The model does not connect outputs back to inputs. Your bench must do it, as `pins_in` does for pins 0-7.

`sw/tests/test_nets.py` has a fuller `Bench` class and reference devices (UART sender and decoder, SPI device, I2C target with clock stretching) that you can import.

### 9.2 Reading a failure

- Nothing fires: print `r.enabled`. Check rule 6 (is there a byte?), the pin levels two edges earlier, and the counter value.
- A row fires one clock late or early: recount with rules 1 and 2 of section 4.
- `r.faults` non-zero: read `m.fault_info` (section 9.6) or run `pncheck`.

### 9.3 `pncheck`

```python
from petri.pncheck import check_text
rep = check_text(text, cfg)        # cfg = PRESETS["feat-safe"]
print(rep.text()); rep.ok          # ok is True when every line is PASS
```

The command line form, `cd sw && python3 -m petri.pncheck ../nets/two_senders.pn`, always uses the `spec` preset (48 rows, 4 counters, 2 channels, no `inc`, no `bridge`). Use the Python call for the real presets.

Output for `nets/two_senders.pn`:

```
states 21, dead markings 0, pin waits 1
PASS       1-safety (no OVERFLOW)
PASS       pin-driver exclusion (no PINCLASH)
PASS       counter-action exclusion
PASS       channel-action exclusion
PASS       mutex {A.DATA A.STOP} {B.DATA B.STOP}
PASS       deadlock freedom
PASS       home-state reachability: home {BUS_FREE A.IDLE B.IDLE} reachable from every state
```

**What it explores.** A state is the marking plus the counter values. `pncheck` lets pin guards, data guards, FIFO contents and delays be anything on any clock, and it ignores priority. So it explores every behaviour the chip can show, and more.

| Check | PASS means | Trust |
|---|---|---|
| 1-safety | no place can ever receive a second token | holds for the chip's rules |
| Pin-driver exclusion | no two pin-action slots can act on one pin at one edge | holds for the chip's rules |
| Counter-action exclusion | no two rows can act on one counter at one edge | holds for the chip's rules |
| Channel-action exclusion | no two rows can `load`, `shift` or `push` one channel at one edge | holds for the chip's rules |
| `mutex {..} {..}` | the groups never hold tokens at the same time: at most one group has any marked place | holds for the chip's rules |
| Deadlock freedom | no reachable state is stuck for every possible input | about the loose model |
| Home state | the home marking can be reached again from every reachable state | about the loose model, assumes helpful inputs |

- A safety PASS holds for every pin sequence, every timing and every slot order.
- A FAIL prints a firing sequence. It may be a false alarm, because the loose model allows inputs the real world never gives. Read the path.
- States that only wait for a pin, a data bit or a byte are counted as "pin waits", not deadlocks.
- `home {P Q}` sets the home marking. Without it, home is the initial marking.
- `terminal {P Q}` declares a dead marking that is intended, for one-shot nets.
- INCOMPLETE means the search hit its bound (10 million states, option `max_states=`) and nothing was proved.

**What it does not cover.**

- Timing. It cannot tell you a bit lasts 434 clocks. Use the model.
- FIFO overrun and data values.
- Runs where the host writes `TOKEN_SET`, `TOKEN_CLR` or `MARK` while the net runs.
- Whether the outside world ever supplies a pin event.
- The gates. It checks the net against the chip's rules, not the hardware.

Some FAILs are intended. A sticky error place that the host must clear fails the home check. A one-shot net fails the deadlock check at its end unless you declare `terminal`.

### 9.4 Proving something about several devices

`pncheck` treats pins as free inputs. So on a chip net it cannot prove anything that depends on how the other device behaves.

To prove a property across devices, write a second **system net** for the checker only. It contains the chip's net and a model of each partner, with every wire replaced by places and test arcs. Properties proved there hold for the model you wrote, not for the pins. Section 10.9 has an example.

### 9.5 Host interface

**SPI.** Mode 0, most significant bit first. `CS_N` is `ui_in[4]`, `SCK` is `ui_in[5]`, `MOSI` is `ui_in[6]`, `MISO` is `uo_out[7]`. `SCK` may be at most one eighth of the chip clock.

A transfer is `CS_N` low, one command byte, then 16-bit words, then `CS_N` high. The command byte is `{read, addr[6:0]}`: bit 7 set means read. The address goes up by one after each word, except on the **stream ports** `ROW_DATA` and `D<k>_FIFO`, where a burst stays on that address.

**Register map** for `feat-safe` and `feat-lean` (both the same). `regmap(cfg)` gives it for any preset.

| Addr | Name | Read | Write |
|---|---|---|---|
| 0x01 | `CTRL` | bit 0 `RUN`, bit 2 `HALT_ON_FAULT` | bit 0 `RUN`, bit 1 `STEP`, bit 2 `HALT_ON_FAULT`, bit 3 `CLR_FAULT` |
| 0x02 | `STATUS` | bit 0 `OVERFLOW`, bit 1 `PINCLASH`, bit 2 `RUN`, bit 3 `BREAK`. Channel k: bit 4+k RX overrun, bit 8+k RX has data, bit 12+k TX full. | |
| 0x03-0x04 | `MARK` | marking, places 0-15 at 0x03, 16-31 at 0x04 | marking. Ignored at an edge where the engine steps. |
| 0x05-0x06 | `TOKEN_SET` | 0 | adds tokens at the next edge, running or stopped |
| 0x07-0x08 | `TOKEN_CLR` | 0 | removes tokens at the next edge, running or stopped |
| 0x09 | `PIN_OUT` | output bits | output bits |
| 0x0A | `PIN_OE` | drive bits | drive bits |
| 0x0B | `PIN_IN` | synchronised inputs | |
| 0x0C-0x13 | `COUNTER` 0-7 | current value | reload register |
| 0x14, 0x16, 0x18, 0x1A | `D0_CFG` to `D3_CFG` | bits 5-0 config, bit 8 TX empty, 9 TX full, 10 RX empty, 11 RX full, 12 overrun | bits 3-0 input pin, bit 4 `msb`, bit 5 `bridge` |
| 0x15, 0x17, 0x19, 0x1B | `D0_FIFO` to `D3_FIFO` | pops RX. 0 if empty. | pushes TX (low 8 bits). Dropped if full. |
| 0x20 | `ROW_SEL` | row | row. The word pointer returns to 0. |
| 0x21 | `ROW_DATA` | 0 on the chip (section 9.7) | word at the pointer, then the pointer advances, on into the next row |
| 0x22-0x24 | `FIRED` | one sticky bit per row, rows 0-15 at 0x22. Reading clears. | |
| 0x25 | `FAULT_INFO` | section 9.6 | |
| 0x26-0x27 | `BP_PLACE` | mask | one bit per place |
| 0x28-0x2A | `BP_ROW` | mask | one bit per row |
| 0x79-0x7F | sizes and ID | 0x79 counters*256 + channels, 0x7A timed rows, 0x7B rows, 0x7C places, 0x7D FIFO depth, 0x7E words per row, 0x7F reads 0x5043 | |

**`CTRL` is written whole.** Every write sets `RUN` and `HALT_ON_FAULT` from bits 0 and 2. Writing 0x08 clears the faults and also stops the engine. To clear faults and keep running write 0x09, or 0x0D with halt-on-fault.

`CLR_FAULT` clears `OVERFLOW`, `PINCLASH`, `BREAK`, every channel's overrun flag and `FAULT_INFO`.

**When a write lands.** A host write takes effect at the next clock edge after its last bit. The engine step at that edge still uses the old values. So `RUN` written at edge n gives the first step at edge n+1. `STEP` (with `RUN` 0) gives exactly one step at the following edge.

**Same-edge rules.**

| Register | Rule |
|---|---|
| Marking | the engine's result, plus `TOKEN_SET`, minus `TOKEN_CLR` |
| `PIN_OUT`, `PIN_OE` | the host value, then firing rows' actions on top |
| `CTRL` | a host write wins over a halt or a breakpoint at the same edge |
| `FIRED` | a row that fires at the clearing edge keeps its bit |
| Faults | a fault raised at the `CLR_FAULT` edge is lost |
| FIFOs | section 7.2 |

`TOKEN_SET` on a marked place does nothing and raises no fault.

**Loading a net.** `asm.image_writes(words, cfg)` returns the list of `(address, [words])` writes, in this order:

1. `CTRL` = 0, to stop the engine.
2. `ROW_SEL` = 0, then **every row**, 9 words each, as one burst on `ROW_DATA`. Unused rows are written as zeros.
3. `MARK`, 2 words.
4. The 8 counter reload registers.
5. `D0_CFG` to `D3_CFG`.
6. `PIN_OUT` and `PIN_OE`.

Then push any first bytes into the TX FIFOs, and write `CTRL` with `RUN`.

Loading rules:

- **Always write every row.** The rows are stored in latches with no reset. After power-up they hold unknown values, and an unknown row may fire.
- **Reset the chip before loading a different net.** A load does not clear the ages, the counter values, the shift registers, the FIFOs, the fault flags, `FIRED` or the breakpoint masks. Only the reset pin clears ages, shift registers and TX FIFOs. `Model.load()` clears them all, so the model hides this.
- Reset clears `RUN`, the marking, the pins (but see section 5.3 for pins 8-14), the reload registers, the channel configs, the counters, the FIFOs and the flags. It does not clear the rows.
- Do not change rows while the engine runs.
- A full load on `feat-safe` is 360 row words plus 16 more. At 16 SPI clocks a word and a 6.25 MHz `SCK` that is 0.99 ms, measured in simulation (`hw/test/load_time.py`).

**Stepping.** Write `CTRL` = 0, then for each step write `CTRL` = 2 and read `MARK`, `PIN_OUT`, `COUNTER` and so on.

### 9.6 Debug: FAULT_INFO and breakpoints

**`FAULT_INFO`** records the first fault since the last `CLR_FAULT`.

| Bits | Meaning |
|---|---|
| 15 | valid |
| 14 | an RX or bridge overrun happened at that edge |
| 13 | `PINCLASH` happened at that edge |
| 12 | `OVERFLOW` happened at that edge |
| 7-0 | where: the lowest overflowing place if bit 12 is set, else the lowest clashing pin, else the lowest overrunning channel |

It names a place, pin or channel, not a row. Find the rows from the assembler's symbol table and `FIRED`.

**Breakpoints.** `BP_PLACE` has one bit per place and `BP_ROW` one bit per row. At an edge where a firing row puts a token into a masked place, or a masked row fires, that step still happens, `RUN` clears at the same edge and `STATUS` bit 3 (`BREAK`) is set until `CLR_FAULT`.

- A host `TOKEN_SET` does not trigger a breakpoint.
- A self-loop on a masked place triggers it every time it fires.
- To continue, write `CTRL` = 0x09. `asm.breakpoint_writes(cfg, places=mask, rows=mask)` gives the writes that set the masks.

*Checked example* `debug`: a net with a deliberate bug, a halt on the fault, and a breakpoint.

<!-- pyexample: debug -->
```python
import sys
sys.path.insert(0, "sw")
from petri import Model, asm, regmap, PRESETS
cfg = PRESETS["feat-safe"]
rm = regmap(cfg)

# Bug: B already holds a token when A's token arrives.
a = asm.assemble_full("place A* B*\nA -> B\n", cfg)
m = Model(cfg)
m.load(a.words, run=False)
m.reg_write(rm["CTRL"], 0x05)            # RUN + HALT_ON_FAULT
m.step(0)                                # the write lands
m.step(0)                                # first engine step: A -> B fires, OVERFLOW
assert m.reg_read(rm["STATUS"]) & 0x07 == 0x01      # OVERFLOW set, RUN cleared
info = m.reg_read(rm["FAULT_INFO"])
assert info == 0x9001                    # valid, OVERFLOW, place 1
assert a.symbols["places"][info & 0xFF] == "B"

# Breakpoint: stop when a token enters DONE.
a = asm.assemble_full("place A* DONE\nA -> DONE after 9\nDONE -> A\n", cfg)
m = Model(cfg)
m.load(a.words, run=False)
done = 1 << a.symbols["places"].index("DONE")
for addr, ws in asm.breakpoint_writes(cfg, places=done):
    for i, w in enumerate(ws):
        m.reg_write(addr + i, w)
m.reg_write(rm["CTRL"], 0x01)
edges = 0
m.step(0)                                # the writes land
while m.reg_read(rm["STATUS"]) & 0x04:   # RUN still set
    m.step(0)
    edges += 1
assert edges == 10                       # after 9: fires on the 10th engine edge
assert m.reg_read(rm["STATUS"]) & 0x08   # BREAK
assert m.reg_read(rm["MARK"]) == done
```

### 9.7 Where the chip differs from the model

The model is the reference for net behaviour. These host-side details differ on the hardware description. Full list: `drafts/DISCREPANCIES.md`.

- `ROW_DATA` reads return 0 on the shipped chip (row readback is not built). The pointer still advances. You cannot read a net back.
- A `ROW_DATA` write reaches the row one clock later than on the model. It matters only if rows are written while the engine runs. Do not do that.
- A load does not clear ages, counters, shift registers or FIFOs (section 9.5).
- A `FIRED` read clears exactly the bits it returned.
- `ROW_SEL` holds 8 bits.

## 10. Worked examples

Each net below is *checked*: it assembles on `feat-safe` and `feat-lean`, the model run described under it passes, and `pncheck` gives the stated result.

### 10.1 UART transmit, tick by tick

8 data bits, least significant bit first, one stop bit. `B` is clocks per bit: 434 gives 115,200 baud at 50 MHz.

<!-- example: uart_tx -->
```
const B = 434
net uart_tx
place IDLE* DATA STOP
pin UTX = 8 high
chan D0 = 0 in UTX lsb
counter n = 0 reload 8

IDLE -> DATA  do load D0, UTX low, reload n
DATA -> DATA  when n != 0 after B-1 do UTX data D0, shift D0, dec n
DATA -> STOP  when n == 0 after B-1 do UTX high
STOP -> IDLE  after B-2
```

Slots on `feat-safe`: the three delayed rows take slots 0, 1, 2 and `IDLE -> DATA` takes slot 24.

With `B` set to 4 and the host writing byte 0x53 before edge 0:

| Edge | Row that fires | Marking after | Wire after | n after |
|---|---|---|---|---|
| 0 | none. The host's byte lands in the TX FIFO. | `IDLE` | 1 | 0 |
| 1 | `IDLE -> DATA` | `DATA` | 0, start bit | 8 |
| 2, 3, 4 | none. `DATA -> DATA` has age 1, 2, 3. | `DATA` | 0 | 8 |
| 5 | `DATA -> DATA` | `DATA` | 1, bit 0 | 7 |
| 9 | `DATA -> DATA` | `DATA` | 1, bit 1 | 6 |
| 13 | `DATA -> DATA` | `DATA` | 0, bit 2 | 5 |
| 17 | `DATA -> DATA` | `DATA` | 0, bit 3 | 4 |
| 21 | `DATA -> DATA` | `DATA` | 1, bit 4 | 3 |
| 25 | `DATA -> DATA` | `DATA` | 0, bit 5 | 2 |
| 29 | `DATA -> DATA` | `DATA` | 1, bit 6 | 1 |
| 33 | `DATA -> DATA` | `DATA` | 0, bit 7 | 0 |
| 37 | `DATA -> STOP` | `STOP` | 1, stop bit | 0 |
| 40 | `STOP -> IDLE` | `IDLE` | 1 | 0 |
| 41 | `IDLE -> DATA`, if another byte waits | `DATA` | 0 | 8 |

Why each number:

1. **Edge 1.** `IDLE` is marked and the FIFO has a byte, so rule 6 lets the `load` row fire. It pops the byte, starts the start bit and sets `n` to 8.
2. **Edge 5.** The token reached `DATA` at edge 1. `after B-1` is `after 3`, so the row fires at edge 1+3+1. The start bit lasted 4 clocks.
3. **The loop.** `DATA -> DATA` sends the end bit, shifts and counts down. It repeats every 4 clocks while `n` is not 0.
4. **Edge 37.** `n` became 0 at edge 33. `DATA -> DATA` is no longer enabled. `DATA -> STOP` became enabled at edge 34 and fires on its 4th enabled edge.
5. **Edge 40.** `STOP -> IDLE` says `after B-2`: 3 clocks. The start row needs one more clock. So the stop bit lasts 4 clocks and frames start exactly 10·B clocks apart.

Both `DATA` rows share the IN place `DATA`, but their counter guards are opposite, so they are never ready together.

`pncheck`: 11 states, every check PASS.

### 10.2 Getting a wait right

| You want | Write | Why |
|---|---|---|
| a loop with period B | `P -> P after B-1` | N+1 rule |
| B clocks in place P, then leave | `P -> Q after B-1` | the token arrives at edge k, leaves at k+B |
| a phase of B clocks that ends with a delayed row followed by an immediate hop | subtract one clock for each immediate hop | each hop costs one clock, as `STOP -> IDLE after B-2` shows |

### 10.3 UART receive, with a glitch filter

<!-- example: uart_rx -->
```
const B = 434
net uart_rx
place IDLE* START BITS STOPW FRAME_ERR
pin URX = 9
chan D0 = 0 in URX lsb
counter n = 0 reload 8

IDLE  -> START  when URX fall
START -> BITS   when URX low after B/2-1 do reload n
START -> IDLE   when URX high
BITS  -> BITS   when n != 0 after B-1 do shift D0, dec n
BITS  -> STOPW  when n == 0 after B-1
STOPW -> IDLE   when URX high do push D0
STOPW -> IDLE FRAME_ERR when URX low, not FRAME_ERR
STOPW -> IDLE   when URX low, FRAME_ERR
```

- `IDLE -> START` catches the falling edge with an immediate row. An edge guard cannot have a delay.
- `START -> BITS` is the **glitch filter**. It needs the line low for B/2 clocks in a row. If the line goes high first, the immediate row `START -> IDLE` fires, and the wait is abandoned.
- `BITS -> BITS` samples one bit every B clocks, in the middle of each bit. `shift` on an `lsb` channel fills bit 7 and moves right, so after 8 shifts the byte is in order.
- The stop bit is checked in its own place by immediate rows. A delayed row guarded by `URX high` would need the line high for its whole wait.
- A low stop bit drops the byte and marks `FRAME_ERR`, a sticky place the host clears with `TOKEN_CLR`. The third `STOPW` row absorbs further errors while `FRAME_ERR` is set, so the place never gets a second token.

Model run (B = 16): a low pulse of 6 clocks is ignored, then the bytes 0x53, 0x00, 0xFF and 0xA5 arrive in the RX FIFO in order. A frame with a low stop bit is dropped and marks `FRAME_ERR`.

`pncheck`: 24 states. Safety and deadlock PASS. Home FAILs by design, because `FRAME_ERR` stays until the host clears it.

### 10.4 SPI controller, mode 0

<!-- example: spi_ctrl -->
```
const H = 8
net spi_ctrl
place IDLE* SETUP LO HI DONE
pin SCK = 10 low
pin MOSI = 11 low
pin CS_N = 12 high
pin MISO = 15
chan D0 = 0 in MISO msb
counter n = 0 reload 8

IDLE  -> SETUP do load D0, CS_N low, reload n
SETUP -> LO    do MOSI data D0
LO    -> HI    after H-1 do SCK high, shift D0, dec n
HI    -> LO    when n != 0 after H-1 do SCK low, MOSI data D0
HI    -> DONE  when n == 0 after H-1 do SCK low, push D0
DONE  -> SETUP do load D0, reload n
DONE  -> IDLE  when D0 empty do CS_N high
```

- `H` is clocks per half period of `SCK`. Keep `H` at 4 or more so `MISO` has time to pass the synchroniser.
- `SETUP` exists because `load` and `data` in one row would send the old byte's bit (3.5). The first bit goes out one hop after the load.
- `LO -> HI` raises `SCK` and shifts: the shift samples `MISO` and moves the next bit to the end. `HI -> LO` drops `SCK` and puts that bit on `MOSI`.
- After 8 bits `HI -> DONE` pushes the received byte to the RX FIFO.
- `DONE` has two exits. With a byte waiting, `DONE -> SETUP` loads it and `CS_N` stays low. With the FIFO empty, `DONE -> IDLE` raises `CS_N`. The two rows cannot both be enabled: `load` needs a byte and `empty` needs none.
- CS_N here is the *output* pad of pin 12, `uo_out[4]`. Only the input pad of pin 12 is shared with the host.

Model run (H = 4 and 8, against a reference device): every byte arrives both ways, `SCK` is high for H clocks and low for H clocks inside a byte, and low for H+2 clocks between bytes of one frame.

`pncheck`: 19 states, every check PASS.

### 10.5 I2C controller with clock stretching

Write transfers with an ACK check. `Q` is a quarter of the SCL period: 125 gives 100 kHz at 50 MHz. Both lines are open drain, so they use pins 0 and 1 with external pull-ups.

<!-- example: i2c_ctrl -->
```
const Q = 125
net i2c_ctrl
place IDLE* S1 LO SET RISE ASET ARISE ACKED NSTOP P1 P2 P3 ERR
pin SCL = 0 z
pin SDA = 1 z
chan D0 = 0 in SDA msb
counter n = 0 reload 8

IDLE  -> S1    when SCL high, SDA high, not ERR do load D0, SDA low, reload n
S1    -> LO    after 2Q-1 do SCL low
LO    -> SET   when n != 0 after Q-1 do SDA od D0
SET   -> RISE  after Q-1 do SCL release
RISE  -> LO    when SCL high after 2Q-1 do SCL low, shift D0, dec n
LO    -> ASET  when n == 0 after Q-1 do SDA release
ASET  -> ARISE after Q-1 do SCL release
ARISE -> ACKED when SCL high, SDA low after 2Q-1 do SCL low
ARISE -> NSTOP ERR when SCL high, SDA high after 2Q-1 do SCL low
ERR   -> ERR   do load D0
ACKED -> LO    do load D0, reload n
ACKED -> P1    when D0 empty after Q-1 do SDA low
NSTOP -> P1    after Q-1 do SDA low
P1    -> P2    after Q-1 do SCL release
P2    -> P3    when SCL high after 2Q-1 do SDA release
P3    -> IDLE  after 2Q-1
```

The host pushes the address byte (address shifted left one, write bit 0), then the data bytes. One transfer runs while bytes wait in the FIFO. Push at most 4 bytes at a time and top up as they leave.

- **START.** `IDLE -> S1` needs both lines high, no `ERR` and a byte waiting. It pulls `SDA` low. `S1 -> LO` pulls `SCL` low 2Q clocks later.
- **One bit.** `LO -> SET` puts the bit on `SDA` with `od`. `SET -> RISE` releases `SCL`. `RISE -> LO` pulls it low again, shifts and counts.
- **Clock stretching is one guard.** `RISE -> LO` says `when SCL high after 2Q-1`. A target that holds `SCL` low keeps that row disabled, so its age stays 0. The 2Q count starts when the line is really high.
- **ACK.** The controller releases `SDA` for the ninth clock. Two rows share the IN place `ARISE`. `SDA` low for 2Q clocks fires the ACK row. `SDA` high fires the NACK row, which also marks `ERR`.
- **Next byte or STOP.** `ACKED -> LO` (immediate, needs a byte) continues. `ACKED -> P1` (delayed, needs the FIFO empty) starts the STOP. Their conditions exclude each other.
- **Errors stay put.** After a NACK the controller sends STOP. `IDLE -> S1` has the inhibitor arc `not ERR`, so it stays off the bus. `ERR -> ERR` drains the FIFO. The host removes the token with `TOKEN_CLR`.

Model run (Q = 4 and 8, against a reference target that stretches the clock at random and sometimes NACKs): the target receives exactly the bytes sent up to any NACK, and `ERR` is marked exactly after a NACK.

`pncheck`: 38 states. Safety and deadlock PASS. Home FAILs by design, because of `ERR`.

This net has no reads, no repeated START and no arbitration between controllers. `nets/demos/i2c_ctrl_rw.pn` adds reads and repeated START.

### 10.6 Two senders on one wire

Two UART transmitters, A and B, drive the same pin. Frames must never overlap.

<!-- example: two_senders -->
```
const B = 434
place BUS_FREE*
pin UTX = 8 high
chan DA = 0 in UTX lsb
chan DB = 1 in UTX lsb
mutex {A.DATA A.STOP} {B.DATA B.STOP}

net A
place IDLE* DATA STOP
counter n = 0 reload 8
IDLE BUS_FREE -> DATA do load DA, UTX low, reload n
DATA -> DATA  when n != 0 after B-1 do UTX data DA, shift DA, dec n
DATA -> STOP  when n == 0 after B-1 do UTX high
STOP -> IDLE BUS_FREE after B-2

net B
place IDLE* DATA STOP
counter n = 1 reload 8
IDLE BUS_FREE -> DATA do load DB, UTX low, reload n
DATA -> DATA  when n != 0 after B-1 do UTX data DB, shift DB, dec n
DATA -> STOP  when n == 0 after B-1 do UTX high
STOP -> IDLE BUS_FREE after B-2
```

- `BUS_FREE` is a global place with one token. Each start row **takes** it and each stop row gives it back.
- Both start rows share the IN place `BUS_FREE`. If both are ready at one edge, the lower slot (A, earlier in the source) fires and B waits.
- The `mutex` line states the property. `pncheck` proves it: 21 states, every check PASS.
- Each net has its own counter index (0 and 1) and its own channel.

**The tempting version is wrong.** Replacing the token with inhibitor arcs, `IDLE -> DATA when not B.DATA, not B.STOP ...` and the mirror for B, lets both start rows fire at the same edge: each looks, sees the other idle, and goes. `pncheck` FAILs that net on pin-driver exclusion and on the mutex (`drafts/inhibitor_two_senders.pn`, also checked). **Looking is not taking.** For exclusion, make the rows consume a shared token.

**It is not fair.** A wins every tie, so B can starve while A's FIFO stays full. `nets/demos/fair_senders.pn` adds a turn token.

Model run (B = 8, both FIFOs loaded at once): the wire carries A's bytes, then B's, as clean frames 10·B apart, with no fault.

### 10.7 Counting events with `inc`

Each rising edge on `EV` earns one output pulse of `W` clocks. Edges that arrive during a pulse are remembered, up to 255.

<!-- example: credits -->
```
const W = 6
place L* READY* PULSE
pin EV = 9
pin OUT = 8 low
counter credit = 0 reload 0

L -> L                 when EV rise     do inc credit
READY L -> PULSE L     when credit != 0 do dec credit, OUT high
PULSE -> READY         after W-1        do OUT low
```

- The counter is a pool of credits. `inc` adds one per edge. The pulse row needs `credit != 0` and takes one.
- **Both counter rows consume and return `L`.** Without it, an `inc` and a `dec` could fire at the same edge, and only the lower slot's action would happen: a lost count with no fault. With the shared place, a tie goes to the `inc` row (earlier in the source), and the `dec` row fires one clock later. No edge is lost.
- `PULSE -> READY` touches neither `L` nor the counter, so the listener keeps running during a pulse.
- The output is low for one clock between two queued pulses: the hop `READY L -> PULSE L`.

Model run: three edges 2 clocks apart give three pulses of exactly 6 clocks, 1 clock apart, and the counter returns to 0.

`pncheck`: every check PASS, including counter-action exclusion. Remove `L` from the two rows and that check FAILs.

### 10.8 Feeding one net from another: the bridge

A UART receiver hands each byte to an SPI controller with no host traffic.

<!-- example: bridge -->
```
const B = 434
const H = 8
pin URX = 9
pin SCK = 10 low
pin MOSI = 11 low
pin CS_N = 12 high
pin MISO = 15
chan D0 = 0 in URX lsb bridge
chan D1 = 1 in MISO msb

net rx
place IDLE* START BITS STOPW FRAME_ERR
counter n = 0 reload 8
IDLE  -> START  when URX fall
START -> BITS   when URX low after B/2-1 do reload n
START -> IDLE   when URX high
BITS  -> BITS   when n != 0 after B-1 do shift D0, dec n
BITS  -> STOPW  when n == 0 after B-1
STOPW -> IDLE   when URX high do push D0
STOPW -> IDLE FRAME_ERR when URX low, not FRAME_ERR
STOPW -> IDLE   when URX low, FRAME_ERR

net spi
place IDLE* SETUP LO HI DONE
counter m = 1 reload 8
IDLE  -> SETUP  do load D1, CS_N low, reload m
SETUP -> LO     do MOSI data D1
LO    -> HI     after H-1 do SCK high, shift D1, dec m
HI    -> LO     when m != 0 after H-1 do SCK low, MOSI data D1
HI    -> DONE   when m == 0 after H-1 do SCK low
DONE  -> SETUP  do load D1, reload m
DONE  -> IDLE   when D1 empty do CS_N high
```

- `D0` is bridged, so `push D0` writes the received byte into `D1`'s TX FIFO. The SPI net's `load D1` row is enabled as soon as a byte is there.
- The TX FIFO between the nets is a 4-byte buffer. The SPI side must drain faster than the UART fills, or a push is dropped and `D0`'s overrun flag is set. `FAULT_INFO` then reads valid, overrun, channel 0.
- The UART receives least significant bit first and SPI sends most significant bit first. The byte value is the same.
- Here the SPI net's `shift D1` shifts in `MISO` bits that are never pushed.

Model run (B = 40, H = 6): 20 random bytes sent on the UART pin come out on SPI in order, with no host access, no fault and no overrun.

`pncheck`: 456 states. Safety and deadlock PASS. Home FAILs by design (`FRAME_ERR`).

### 10.9 A handshake, and a proof about two devices

A four-phase handshake. The chip raises `REQ`, waits for `ACK` high, drops `REQ`, waits for `ACK` low.

<!-- example: handshake -->
```
net hs
place IDLE* HOLD DROP
pin REQ = 8 low
pin ACK = 9
IDLE -> HOLD when ACK low  do REQ high
HOLD -> DROP when ACK high do REQ low
DROP -> IDLE when ACK low
```

`pncheck` on this net proves 1-safety and no pin clash for any `ACK` input. It cannot say anything about the responder, because `ACK` is a free input.

To prove something about the pair, write the **system net**: both devices, each wire replaced by the place that drives it.

<!-- example: handshake_system -->
```
# Chip side: REQ is high exactly while R_HOLD is marked.
# Responder side: ACK is high exactly while S_ACK is marked.
place R_IDLE* R_HOLD R_DROP S_IDLE* S_ACK
mutex {R_IDLE} {S_ACK}

R_IDLE -> R_HOLD when S_IDLE      # chip: ACK low, raise REQ
S_IDLE -> S_ACK  when R_HOLD      # responder: sees REQ high, raises ACK
R_HOLD -> R_DROP when S_ACK       # chip: ACK high, drop REQ
S_ACK  -> S_IDLE when R_DROP      # responder: sees REQ low, drops ACK
R_DROP -> R_IDLE when S_IDLE      # chip: ACK low, ready again
```

`pncheck`: 5 states, every check PASS. The mutex says the chip is never back in `R_IDLE` while the responder still holds `ACK`.

What this proof is worth: it covers the system net as written. It assumes the responder behaves like the model, and it ignores the two-clock synchroniser delay on each wire. Keep the chip net's pin guards matched one for one with the system net's test arcs, and check the timing on the model.

## 11. Patterns

Every pattern below is used in a checked example or a library net.

| Need | Pattern |
|---|---|
| Wait B clocks | `P -> Q after B-1` |
| Repeat every B clocks | `P -> P after B-1` |
| Wait for an edge, then time from it | immediate row with `PIN fall`, then a delayed row from the next place |
| Glitch filter: level must hold for N clocks | `P -> Q when PIN low after N-1`, plus `P -> BACK when PIN high` |
| Stretchable wait | put the pin level in the guard of the delayed row: the count restarts when it drops |
| Timeout | two rows out of one place: `WAIT -> GOT when ACK high` and `WAIT -> LATE after N-1`. On a tie the delayed row wins. |
| Count N bits | `reload`, then a loop `when n != 0 ... dec n`, exit `when n == 0` |
| Wait for a byte | a row with `load CH`: enabled only when the TX FIFO has one |
| Finish when no bytes are left | a row with `when CH empty` |
| Send a bit and advance | `PIN data CH, shift CH` in one row |
| Branch on the next data bit | two rows out of one place, `when CH bit1` and `when CH bit0` |
| Mutual exclusion | one shared place with one token, consumed by each entry row and returned by each exit row |
| Sticky error the host must clear | an `ERR` place set by the error row, `not ERR` on the start row, host `TOKEN_CLR` |
| Fork | `P -> A B`: two tokens, two independent threads |
| Join | `A B -> P`: fires when both are marked |
| One-shot | end in a place with no exit, declare `terminal {..}`, host re-arms with `MARK` or `TOKEN_SET` |
| Host trigger | a row whose IN place the host marks with `TOKEN_SET` |
| Net-to-net byte stream | `bridge` on the producer's channel |

## 12. Common mistakes

| Mistake | What happens | Fix |
|---|---|---|
| `after B` for a B-clock wait | the wait is B+1 clocks | `after B-1` |
| Forgetting hop clocks | a phase is one clock longer per immediate hop | subtract them, as `after B-2` in UART transmit |
| A delayed row guarded by `PIN high` when you meant "high at the end" | the pin must stay high for the whole wait | time in one row, test in an immediate row from the next place |
| An edge guard with a delay | assembler error | catch the edge in an immediate row |
| `load CH, PIN data CH` in one row | the pin gets the old byte's bit | send the first bit one hop later |
| Exclusion by inhibitor arcs alone | both rows can fire at one edge | make both consume a shared token |
| `inc` and `dec` of one counter in rows that can fire together | one action is lost, no fault | give the rows a shared IN place |
| Two rows that can use one channel at one edge | one action is lost, no fault; `pncheck` reports it as "channel-action exclusion" | give the rows a shared IN place |
| Counting before a `reload` | the counter starts at 0 and `dec` wraps to 255 | reload in the row that starts the frame |
| Two channels in one row | assembler error | split the row |
| `release` or `od` on pins 8-14 | those pads always drive | use pins 0-7 |
| Reading back an output on pins 8-14 | the input is a different pad | use pins 0-7, or wire the pads together |
| A protocol input on pins 12-14 | host SPI traffic appears on it | use pins 0-11 or 15 |
| Expecting an idle-high level before load | pads `uo_out` start at the level `ui_in[7]` has during reset | hold `ui_in[7]` high through reset (section 5.3) |
| Putting a token into a place that may be marked | `OVERFLOW`, token lost | add a place, or an inhibitor arc as in `FRAME_ERR` |
| A row with no IN place (`- -> P`) | assembles, never fires | give it an IN place |
| `n==0` without spaces | "bad guard" | `n == 0` |
| More than 16 undelayed rows and a priority assumption | the extra rows land in low slots and win | pin the rows with `@` |
| Writing `CTRL` = 8 to clear a fault | it also clears `RUN` | write 9 |
| Loading a new net without a reset | old ages, counters, shift registers and FIFO bytes remain | pulse reset, then load |
| Leaving unused rows unwritten | latches hold unknown rows | always write all rows |
| More than 4 bytes pushed at once | the extra writes are dropped | watch TX full in `STATUS` |
| A sticky error place | the home check fails | expected. Say so. |
| Using `python3 -m petri.pncheck` for a `feat` net | it checks against `spec` sizes | call `check_text(text, cfg)` |

## 13. Limits

- 32 places, 40 rows (24 of them delayed), 8 counters, 4 channels, 16 pins.
- Places hold one token. Counting is done with counters and FIFOs.
- Counters are 8 bits and compare only with zero.
- A delay is at most 65,536 clocks: 1.3 ms at 50 MHz. Longer waits need a counter loop around a delayed row.
- Channels are 8 bits wide with 4-byte FIFOs. There is no packet memory.
- Per row: 2 test arcs, 2 pin guards, 1 counter guard, 1 data guard, 2 pin actions, 1 counter action, 1 data action, 1 channel.
- No arithmetic, no comparisons between counters, no checksums.
- Inputs are sampled once per clock, with a fixed 2-edge delay. Pulses shorter than a clock can be missed.
- Ties are settled by slot number. There is no built-in fairness.
- `pncheck` proves safety per net against the chip's rules. It does not prove timing.
- Speed comes from the layout tool's timing analysis. No chip has been measured.

## 14. Appendix: row bits and the image

For `feat-safe` and `feat-lean`. `config.row_fields(cfg)` gives the offsets for any preset.

A row is 9 words. Fields are packed from bit 0 of word 0 upward. Word 0 is the first word sent through `ROW_DATA`.

| Field | First bit | Width | Encoding |
|---|---|---|---|
| IN | 0 | 32 | bit p = place p |
| OUT | 32 | 32 | bit p = place p |
| T0: IDX, VALID, POL | 64, 69, 70 | 5, 1, 1 | POL 0 read arc, 1 inhibitor arc |
| T1: IDX, VALID, POL | 71, 76, 77 | 5, 1, 1 | |
| PG0: PIN, MODE | 78, 82 | 4, 3 | 0 none, 1 high, 2 low, 3 rise, 4 fall. 5-7: never true. |
| PG1: PIN, MODE | 85, 89 | 4, 3 | |
| CG: CTR, MODE | 92, 95 | 3, 2 | 0 none, 1 == 0, 2 != 0. 3: never true. |
| DG: MODE | 97 | 2 | 0 none, 1 bit is 1, 2 bit is 0, 3 TX empty |
| PA0: PIN, MODE | 99, 103 | 4, 3 | 0 none, 1 HIGH, 2 LOW, 3 TOGGLE, 4 DATA, 5 RELEASE, 6 OD_DATA. 7: no change, but counts for `PINCLASH`. |
| PA1: PIN, MODE | 106, 110 | 4, 3 | |
| CA: CTR, MODE | 113, 116 | 3, 2 | 0 none, 1 RELOAD, 2 DEC, 3 INC |
| DA: CHAN, MODE | 118, 120 | 2, 2 | 0 none, 1 LOAD, 2 SHIFT, 3 PUSH. CHAN is the row's one channel. |
| DELAY | 128 | 16 | word 8. Ignored in immediate slots. |

The flat image from `asm.assemble` is: all rows (9 words each, slot 0 first), `MARK` (2 words), 8 reload values, 4 channel configs, `PIN_OUT`, `PIN_OE`. That is 376 words on `feat-safe` and 412 on `feat-lean`.

`asm.disassemble(words, cfg)` turns an image back into text with generic names.

## 15. Net library

All of these assemble on `feat-safe` and `feat-lean` except where noted. Sizes are places, rows, delayed rows, counters, channels.

| Net | Sizes | What it shows |
|---|---|---|
| `nets/uart_tx.pn` | 3, 4, 3, 1, 1 | section 10.1 |
| `nets/uart_rx.pn` | 5, 8, 3, 1, 1 | section 10.3 |
| `nets/spi_ctrl.pn` | 5, 7, 3, 1, 1 | section 10.4 |
| `nets/spi_dev.pn` | 4, 9, 0, 1, 1 | SPI device, no delayed rows |
| `nets/i2c_ctrl.pn` | 13, 16, 13, 1, 1 | section 10.5 |
| `nets/ws2812.pn` | 7, 10, 5, 1, 1 | LED strip, branch on the data bit |
| `nets/onewire_reset.pn` | 8, 6, 3, 0, 0 | one-shot that ends in a dead marking |
| `nets/two_senders.pn` | 7, 8, 6, 2, 2 | section 10.6 |
| `nets/four.pn` | 26, 35, 22, 4, 4 | UART both ways, SPI and I2C in one image |
| `nets/bridge_uart_spi.pn` | 10, 15, 6, 2, 2 | section 10.8 |
| `nets/demos/fair_senders.pn` | 9, 10, 6, 2, 2 | turn token, rows pinned with `@` |
| `nets/demos/gpib_talker.pn` | 11, 11, 1, 0, 1 | three-wire handshake with several listeners |
| `nets/demos/gpib_bus.pn` | 16, 16, 0, 0, 0 | its system net |
| `nets/demos/i2c_referee.pn` | 21, 38, 1, 1, 0 | passive bus watcher with a watchdog |
| `nets/demos/i2c_ctrl_rw.pn` | 28, 36, 22, 1, 2 | I2C reads and repeated START, command channel |
| `nets/demos/uart_spi_bridge2.pn` | 22, 28, 14, 2, 2 | backpressure with a ring of slots |
| `nets/demos/token_ring.pn` | 6, 8, 5, 1, 1 | several chips sharing a bus |
| `nets/demos/token_ring_system.pn` | 15, 15, 0, 0, 0 | its system net |
| `nets/demos/railway.pn` | 18, 14, 2, 0, 0 | interlocking with mutex proofs |
| `nets/demos/drums.pn` | 13, 14, 9, 3, 0 | fork and join |
| `nets/demos/uart_spi_bridge4.pn` | 44 places | **does not fit**: needs more than 32 places |

`nets/README.md` and `nets/demos/README.md` give each net's timing and test results on the model. Those tests were run on the older `spec` and `big` presets. `drafts/check_manual.py` confirms that every net above still assembles on both candidates and passes the `pncheck` safety checks on `feat-safe`.
