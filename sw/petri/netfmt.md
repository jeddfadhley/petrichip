# PetriChip net format, config image and model API

Lane A, owner of `sw/petri/`. Authoritative semantics: SPEC.md 1.3. Choices
SPEC leaves open are logged in `notes/QUESTIONS-A.md` (Q numbers below).
All sizes come from `petri.config.Config` (P places, R rows, T timed rows,
C counters, K channels, D FIFO depth); `SPEC` is the SPEC.md preset.

## 1. Python API (stable; other lanes code against this)

```python
from petri import Config, SPEC, Model, asm
cfg   = SPEC
words = asm.assemble(text, cfg)          # flat config image, list of 16-bit ints
a     = asm.assemble_full(text, cfg)     # .words .symbols .rows .dot() .writes()
text2 = asm.disassemble(words, cfg)      # assemble(text2, cfg) == words
m = Model(cfg); m.load(words)            # load also sets RUN (run=False to not)
r = m.step(pins_in)                      # one clock; pins_in = 16-bit engine pin inputs
r.pins_out, r.oe                         # 16-bit registers after this edge
r.marking                                # int bitmask after this edge
r.ages                                   # list[T] after this edge
r.fired, r.enabled, r.ready              # row bitmasks for this edge
r.faults                                 # sticky: bit0 OVERFLOW, bit1 PINCLASH
r.counters, r.channels                   # values after the edge
m.reg_write(addr, value); m.reg_read(addr)   # host registers (section 5)
petri.model.ModelSpi(m)                  # .transfer(bytes) for sw/petri_host.Host
m.trace                                  # per-clock dicts when Model(cfg, trace=True)
m.trace_json(symbols)                    # JSON for the visualiser (section 6)
```

## 2. Text format (`.pn`)

One statement per line; `#` starts a comment. Names are `[A-Za-z_][\w.]*`.

```
const B = 434                 # integer constants; expressions allowed
net uart_tx                   # optional: names below are local, seen as uart_tx.X
place IDLE* DATA STOP         # * = initially marked; indices allocated in order
pin TX = 0 high               # engine pin index, optional init: high|low|z (default z)
pin RX = 9
chan D0 = 0 in RX lsb         # channel index, SHIFT input pin, lsb|msb first
counter n = 0 reload 8        # counter index (omit "= i" to auto-allocate), reload
mutex {A.DATA A.STOP} {B.DATA B.STOP}   # property for the checker, no hardware

IDLE -> DATA  do load D0, TX low, reload n
DATA -> DATA  when n != 0 after B-1 do TX data D0, shift D0, dec n
DATA -> STOP  when n == 0 after B-1 do TX high
STOP -> IDLE  after B-1
```

Row: `[@index] INS -> OUTS [when GUARDS] [after EXPR] [do ACTIONS]`.
`INS`/`OUTS` are space-separated places or `-` for none. A row needs at
least one IN place (Q5). Guards and actions are comma-separated (`and` also
separates guards).

| Guard | Field |
|---|---|
| `P` / `not P` | test arc: read / inhibitor (at most 2) |
| `PIN high`/`low`/`rise`/`fall` | pin guard (at most 2) |
| `CTR == 0` / `CTR != 0` | counter guard (1) |
| `CH bit1` / `CH bit0` / `CH empty` | data guard (1); `empty` = TX FIFO empty |

| Action | Field |
|---|---|
| `PIN high`/`low`/`toggle`/`release` | pin action (at most 2) |
| `PIN data CH` / `PIN od CH` | pin action DATA / OD_DATA from CH's end bit |
| `reload CTR` / `dec CTR` | counter action (1) |
| `load CH` / `shift CH` / `push CH` | data action (1) |

A row has one channel field, shared by its data guard, data action and
DATA/OD_DATA pin actions; they must name the same channel.

`after N` sets the raw DELAY field to N: the row fires on its (N+1)th
consecutive enabled clock, so a self-loop with `after N` has period N+1
(Q3). Expressions: integers (dec/0x), constants, `+ - * / ( )`, and
`2Q` meaning `2*Q`; `/` is floor division.

Row placement: rows with `after N`, N > 0, take timed slots 0..T-1 in source
order; other rows take slots T..R-1, then spare timed slots, in source order
(Q14). Lower slot wins
conflicts, so every timed row outranks every immediate row. `@i` places a
row at slot i explicitly (a delayed row must have i < T). Edge guards with
N > 0, over-budget nets and resource clashes are errors.

Linking: several `net` sections in one text (or `asm.assemble([t1, t2])`)
share one image; places, counters and constants declared after `net X` are
local to X (`X.name` from outside). Pins and channels are global.

## 3. Row word layout

Fields packed LSB first into the row's words (word 0 holds bits 15..0, and
is the first word streamed through ROW_DATA). Widths: `pb = clog2(P)`,
`cb = clog2(C)`, `kb = clog2(K)` (each at least 1).

| Field | Width | Encoding |
|---|---|---|
| IN | P | bit p = place p |
| OUT | P | |
| T0, T1 | pb + 1 + 1 | IDX, VALID, POL (0 read, 1 inhibitor) |
| PG0, PG1 | 4 + 3 | PIN, MODE: 0 none, 1 high, 2 low, 3 rise, 4 fall |
| CG | cb + 2 | CTR, MODE: 0 none, 1 ==0, 2 !=0 |
| DG | 2 | 0 none, 1 bit==1, 2 bit==0, 3 TX empty |
| PA0, PA1 | 4 + 3 | PIN, MODE: 0 none, 1 HIGH, 2 LOW, 3 TOGGLE, 4 DATA, 5 RELEASE, 6 OD_DATA |
| CA | cb + 2 | CTR, MODE: 0 none, 1 RELOAD, 2 DEC |
| DA | kb + 2 | CHAN, MODE: 0 none, 1 LOAD, 2 SHIFT, 3 PUSH |
| DELAY | delay_bits | starts at the next word boundary; stored for rows < T only |

Exact offsets: `petri.config.row_fields(cfg)`. SPEC preset: 119 bits + DELAY
in word 8 = 9 words per row. Immediate rows' DELAY bits are ignored and read
back as 0.

## 4. Config image (flat word list)

`config.image_layout(cfg)`: `ROWS` (R x row_words), `MARK` (ceil(P/16)
words, word 0 = places 15..0), `RELOAD` (C words), `CHAN_CFG` (K words),
`PIN_OUT`, `PIN_OE`. `asm.image_writes(words, cfg)` turns an image into the
host register writes that load it (rows via ROW_SEL/ROW_DATA, MARK, counter
reloads, D_CFG, PIN_OUT/OE). `Model.load(words)` has the same effect,
immediately, and clears ages, counters to 0, FIFOs, shift registers, faults,
FIRED.

D_CFG word: bits 3..0 SHIFT input pin, bit 4 MSB-first (0 = LSB first).

## 5. Registers (`config.regmap(cfg)`; SPEC preset matches SPEC 1.4)

| Name | Words | Read | Write |
|---|---|---|---|
| CTRL | 1 | bit0 RUN, bit2 HALT_ON_FAULT | bit0 RUN, bit1 STEP, bit2 HALT, bit3 CLR_FAULT |
| STATUS | 1 | bit0 OVERFLOW, bit1 PINCLASH, bit2 RUN; bits 4+k RX overrun, 8+k RX non-empty, 12+k TX full (k < 4) | - |
| MARK | ceil(P/16) | marking | marking (ignored while running) |
| TOKEN_SET / TOKEN_CLR | ceil(P/16) each | 0 | set / clear places at the next edge |
| PIN_OUT, PIN_OE | 1 each | register | register (a firing row's action on the same pin wins) |
| PIN_IN | 1 | synchronised inputs | - |
| COUNTER | C | value | reload |
| CHAN | 2 per channel | D_CFG: cfg bits 4..0, bit8 TX empty, 9 TX full, 10 RX empty, 11 RX full, 12 overrun; D_FIFO: pop RX (0 if empty) | D_CFG: cfg; D_FIFO: push TX (dropped if full) |
| ROW_SEL | 1 | row | row (word pointer to 0) |
| ROW_DATA | 1 | word at pointer, advance | word at pointer, advance (row, word) |
| FIRED | ceil(R/16) | sticky fired bits; reading a word clears it | - |

ROW_DATA and D_FIFO are stream ports: a burst stays on that address; every
other address auto-increments (Q9).

Timing (Q8): a host write lands at the next clock edge like any register;
that edge's engine step uses the pre-write values (so RUN written at edge n
first steps at edge n+1). Where host and engine touch one register at one
edge: marking = (engine result | TOKEN_SET) & ~TOKEN_CLR; FIFOs pop (engine
LOAD, host RX read) before push; FIRED keeps bits fired at that edge. Read
side effects (RX pop, FIRED clear, ROW_DATA advance) land at the next edge.
STEP while stopped steps exactly once at the following edge.

## 6. Trace JSON (visualiser)

`Model(cfg, trace=True)`; `m.trace_json(symbols)` returns

```json
{"config": {"places":32, "rows":48, "timed":32, ...},
 "symbols": {"places": ["IDLE", ...], "rows": ["IDLE->DATA", ...], "pins": {"TX":0}},
 "clocks": [{"t":0, "pins_in":0, "pins_out":1, "oe":1, "marking":[0],
             "enabled":[0], "ready":[0], "fired":[0], "ages":{"3":5},
             "counters":[8,0,0,0], "faults":0,
             "chan":[{"sr":165,"tx":[1,2],"rx":[]}]}, ...]}
```

Lists of places/rows are indices; `ages` lists non-zero ages only; every
value is the state after edge `t`, except `enabled`/`ready`/`fired`, which
are the decisions taken at edge `t`.
