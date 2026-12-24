# PetriChip net format, config image and model API

The rules are in SPEC.md 1.3. Choices
SPEC leaves open are logged in `notes/QUESTIONS-A.md` (Q numbers below).
All sizes come from `petri.config.Config` (P places, R rows, T timed rows,
C counters, K channels, D FIFO depth); `DEFAULT` is the shipped
chip, preset `feat-safe`: P 32, R 40, T 24, C 8, K 4, D 4. `SPEC` is the first plan, with 48 rows.

## 1. Python API (stable)

```python
from petri import Config, DEFAULT, Model, asm
cfg   = DEFAULT                          # the shipped chip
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
mutex {IDLE} {DATA} {STOP}    # property for the checker, no hardware

IDLE -> DATA  do load D0, TX low, reload n
DATA -> DATA  when n != 0 after B-1 do TX data D0, shift D0, dec n
DATA -> STOP  when n == 0 after B-1 do TX high
STOP -> IDLE  after B-2
```

In a text with several nets, a `mutex` can name places in each: `mutex {A.DATA A.STOP} {B.DATA B.STOP}`.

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
`2Q` meaning `2*Q`; `/` (or `//`) is floor division. Text outside comments is plain ASCII.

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
| CA | cb + 2 | CTR, MODE: 0 none, 1 RELOAD, 2 DEC, 3 INC (section 9) |
| DA | kb + 2 | CHAN, MODE: 0 none, 1 LOAD, 2 SHIFT, 3 PUSH |
| DELAY | delay_bits | starts at the next word boundary; stored for rows < T only |

Exact offsets: `petri.config.row_fields(cfg)`. The shipped chip has 122 bits, then DELAY
in word 8, so 9 words per row (`SPEC`: 119 bits, also 9 words). Immediate rows' DELAY bits are ignored and read
back as 0.

## 4. Config image (flat word list)

`config.image_layout(cfg)`: `ROWS` (R x row_words), `MARK` (ceil(P/16)
words, word 0 = places 15..0), `RELOAD` (C words), `CHAN_CFG` (K words),
`PIN_OUT`, `PIN_OE`. `asm.image_writes(words, cfg)` turns an image into the
host register writes that load it (rows via ROW_SEL/ROW_DATA, MARK, counter
reloads, D_CFG, PIN_OUT/OE). `Model.load(words)` has the same effect,
immediately, and clears ages, counters to 0, FIFOs, shift registers, faults,
FIRED.

D_CFG word: bits 3..0 SHIFT input pin, bit 4 MSB-first (0 = LSB first), bit 5 bridge (section 9).

## 5. Registers (`config.regmap(cfg)`; addresses: SPEC 1.4 and 1.5)

| Name | Words | Read | Write |
|---|---|---|---|
| CTRL | 1 | bit0 RUN, bit2 HALT_ON_FAULT | bit0 RUN, bit1 STEP, bit2 HALT, bit3 CLR_FAULT |
| STATUS | 1 | bit0 OVERFLOW, bit1 PINCLASH, bit2 RUN; bits 4+k RX overrun, 8+k RX non-empty, 12+k TX full (k < 4) | - |
| MARK | ceil(P/16) | marking | marking (ignored while running) |
| TOKEN_SET / TOKEN_CLR | ceil(P/16) each | 0 | set / clear places at the next edge |
| PIN_OUT, PIN_OE | 1 each | register | register (a firing row's action on the same pin wins) |
| PIN_IN | 1 | synchronised inputs | - |
| COUNTER | C | value | reload |
| CHAN | 2 per channel | D_CFG: cfg bits 5..0, bit8 TX empty, 9 TX full, 10 RX empty, 11 RX full, 12 overrun; D_FIFO: pop RX (0 if empty) | D_CFG: cfg; D_FIFO: push TX (dropped if full) |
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
{"config": {"places":32, "rows":40, "timed":24, ...},
 "symbols": {"places": ["IDLE", ...], "rows": ["IDLE->DATA", ...], "pins": {"TX":0}},
 "clocks": [{"t":0, "pins_in":0, "pins_out":1, "oe":1, "marking":[0],
             "enabled":[0], "ready":[0], "fired":[0], "ages":{"3":5},
             "counters":[8,0,0,0,0,0,0,0], "faults":0,
             "chan":[{"sr":165,"tx":[1,2],"rx":[]}]}, ...]}
```

Lists of places/rows are indices; `ages` lists non-zero ages only; every
value is the state after edge `t`, except `enabled`/`ready`/`fired`, which
are the decisions taken at edge `t`.

## 7. Lean variant (SPEC 1.3b)

`Config(lean=True)` (presets `spec-lean`, `mid-lean`, `big-lean` in
`petri.config.PRESETS`; `petri.config.lean_of(cfg)`). Image, row layout and
registers are identical to the full config of the same sizes. The model
differs in two places only:

* Pins: every acting slot gives `model.lean_code(mode, bit)` (HIGH 1, LOW 2,
  TOGGLE 3, RELEASE 5, DATA bit?1:2, OD_DATA bit?6:2, mode 7 gives 0). The
  pin applies the OR of these codes (`model.lean_apply`): 0/4 keep, 1 high,
  2 low, 3 toggle, 5 release, 6/7 out=0 oe=0. PINCLASH as in the full config.
* OVERFLOW (fault bit 0) only for a token produced into a place that is marked
  and not consumed this clock. Two producers into one empty place are not
  flagged.

On any net that pncheck accepts, full and lean give equal `StepResult`s on
every clock.


## 8. `home` and `terminal`

Properties for pncheck, like `mutex`; no hardware, no image bits.

```
home {IDLE}                              # home marking (default: the initial marking)
terminal {DONE PRESENT} {DONE ABSENT}    # dead markings that are intended
terminal {}                              # the empty marking
```

A marking is a `{..}` set of places (net-local names as everywhere). One
`home` per text; `terminal` lines add up. `Assembly.home` is a bitmask or
None, `Assembly.terminals` a list of bitmasks, `Assembly.place_names(mask)`
turns one into names. `pncheck.check_text` passes them to the checker
(keyword `home=` / `terminal=` arguments override). Expressions: a number
directly before a name means multiply (`2Q`) only when it starts a token, so
`T0H`, `Q2` and `0x1F` are what they look like (fixed 23 Dec; `T0H` used
to read as `T0*H`).

`sw/tests/test_web_mutants.py` checks that `web/js/pn.js` accepts and rejects the same
texts as `asm.py`, with the same images and the same errors.
The browser viewer (`web/js/pn.js`, `web/js/model.js`) is a port of
`asm.py` and `model.py`: same grammar, slots, names and clocks.
`web/samples/make_traces.py` makes a model trace per `nets/*.pn` and
`node web/check.js` replays each in JS, every field of every clock.

## 9. Features (SPEC 1.5)

`Config` switches `bridge`, `fault_capture`, `breakpoint`, `ctr_inc`, all
False by default (then everything above holds unchanged, including
`regmap` and the image). The shipped `feat-safe` has all four on, and so do
`feat` and `feat-lean` (P 32, R 44, T 28, C = 8, K = 4, D = 4) and `config.SMALL_FEAT` (cosim size, P16 R8 T4 C4 K2
D4). `cfg.chan_cfg_mask` is 0x3F with the bridge, else 0x1F.

| Text | Field | Needs |
|---|---|---|
| `chan D0 = 0 in RX lsb bridge` | D_CFG bit 5 (`config.CHAN_BRIDGE`) | `bridge`, partner k^1 exists |
| `inc CTR` | CA_MODE 3 (`config.CA_INC`) | `ctr_inc` |

Without `ctr_inc` the assembler rejects `inc`, and CA_MODE 3 in an image is
no action (model, pncheck and RTL). The disassembler prints `bridge` / `inc`.

Model state: `m.fault_info` (FAULT_INFO word), `m.bp_place`, `m.bp_row`
(masks), `m.bp_hit` (STATUS bit 3, `config.STATUS_BREAK`). `load()` clears
fault_info and bp_hit, not the masks. Registers, after FIRED, only when the
switch is on:

| Name | Words | Read | Write |
|---|---|---|---|
| FAULT_INFO | 1 | bit 15 valid, 14..12 kinds (`FI_OVERRUN`, `FI_PINCLASH`, `FI_OVERFLOW`), 7..0 where: lowest overflowing place, else clashing pin, else overrun channel | - (CLR_FAULT clears) |
| BP_PLACE | ceil(P/16) | mask | mask |
| BP_ROW | ceil(R/16) | mask | mask |

`asm.breakpoint_writes(cfg, places, rows)` gives the host writes for two
masks. Timing: the masks are host registers (land at the next edge); a hit
clears RUN at the edge of the hitting step, before that edge's host CTRL
write (so RUN=1 at the same edge resumes). Exact rules: SPEC.md 1.5. On
the model's clock the order is: engine LOADs, then PUSHes (bridged pushes
see the partner's pop first), then host ops (a host D_FIFO push into a TX
FIFO that a bridge pushed into at this edge is dropped).

`sw/tests/test_features.py` tests each switch, and runs every SPEC net on
`spec`/`mid`, `feat` and `feat-lean` in lockstep (identical while the
features are unused). `nets/bridge_uart_spi.pn` is the bridge demo.

## 10. (no section)

Left out on purpose: code and notes cite sections 11 and 12 by number.

## 11. Text expansions: `after long` and `then`

Both only write more rows of the kind above. The image format, the chip and the
model do not know about them. Helper places have a `~` in their name (it cannot
be typed) and come after every declared place, so declared indexes do not move.
Helper rows take their slots after all written rows, so a written row has the slot it would have without them.

**`after long N`** is exactly `after N`, for N up to 2^counter_bits x 2^delay_bits - 1
(16,777,215 clocks, 335 ms at 50 MHz), or it is refused. N below 2^delay_bits gives the
ordinary row. Otherwise `W -> X when G after long N do ACT` becomes

```
W W~wait -> X W~rest     when G, n == 0 after J do ACT                   # the row, in its own slot
W~rest -> W~wait         when W, G do reload n                           # start, on clock 1
W~wait -> W~wait         when W, G, n != 0 after K do dec n              # tick
W~wait -> W~wait         when W, G, n == 0 after J+1 do reload n         # again
W~wait -> W~rest         when not W                                      # cancel; one per condition in G, negated
```

with `reload n` = c >= 1 and 2 + c(K+1) + J = N + 1, so it fires on the (N+1)th clock in a row on
which W and G hold. `again` is there only if another row takes W. It covers the clock on which this row is due but a
row in a lower slot has the token: a plain wait then starts afresh, and so does this one.
Cost: 2 places, the lowest free counter, 1 or 2 more timed rows, and 1 undelayed row plus one per condition.
`W~rest` starts marked and is added to `home` and `terminal` markings.

A plain wait restarts when any enabling condition of its row fails for a clock. The loop can watch at most 2 places (IN places, read
arcs and `not` places together) and 2 pin levels. Refused, because it can't watch them: `load` in the row's first action group, a counter guard, a
data guard, an edge guard, a third place. Write two rows instead: `W -> V after long N`, then `V -> X do load D`.
That waits first and tests afterwards, which isn't the same as a wait that restarts.
`push` is allowed: a full FIFO drops the byte and doesn't stop the row.

One difference is left to the host: a write to `MARK` on a stopped chip replaces the helper places too. Keep the
`~rest` bit set in it, or use `TOKEN_SET` and `TOKEN_CLR`.
`sw/tests/test_after_long.py` compares every allowed combination with the plain row over all input sequences.

**`do A then B then C`**: each `then` is one more undelayed row and one more place.
Its actions happen one clock after the group before it, and the OUT tokens arrive
with the last group. Every group has a row's own action limits and channel.
Between groups the token is in the helper place `P~then`. In each `mutex` that place
joins the groups that name an OUT place of the row, or, if none does, those
that name an IN place. Test arcs elsewhere do not see it.

## 12. What the assembler refuses

Anything two readers could take two ways is an error.

* Declarations that disagree (the last one used to win for every row): a constant, pin, channel
  or counter with two values, two start levels for one pin, two option sets for one
  channel, two reload values for one counter (no `reload` means 0), an explicit counter index already given
  to an unindexed counter. The same line twice is fine, so linked texts can share a header.
* Names: a word of the language, `then` and `long` included; anything but `[A-Za-z_][A-Za-z0-9_.]*`.
* Sets and sides: a place named twice in one `{..}` or on one side of a row, an empty `mutex` group,
  text outside the braces, `-` beside a name.
* Lists: an empty item (`when C and`, `do X high,`), an empty `when` or `do`.
* Expressions: `6/2Q`, division by 0, `007`.
* Characters: outside comments, anything but printable ASCII, space and tab. Anywhere, also in a comment, a line
  break other than LF and CR LF (CR alone, U+000B, U+000C, U+001C to U+001E, U+0085, U+2028, U+2029).

`Assembly.notes` lists what each `after long` costs, rows with no IN place and rows with nothing after `->` (read as `-`); `pncheck` prints them.
