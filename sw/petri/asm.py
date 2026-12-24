"""pnasm: PetriChip net assembler / disassembler (format: netfmt.md)."""
import re
from dataclasses import dataclass, field

from . import config as C
from .config import Config, row_fields, image_layout, regmap, NPINS


class AsmError(Exception):
    pass


NAME = r"[A-Za-z_][\w.]*"
PG_MODES = {"high": C.PG_HIGH, "low": C.PG_LOW, "rise": C.PG_RISE, "fall": C.PG_FALL}
PA_MODES = {"high": C.PA_HIGH, "low": C.PA_LOW, "toggle": C.PA_TOGGLE, "release": C.PA_RELEASE}
DG_MODES = {"bit1": C.DG_BIT1, "bit0": C.DG_BIT0, "empty": C.DG_TXEMPTY}
DA_MODES = {"load": C.DA_LOAD, "shift": C.DA_SHIFT, "push": C.DA_PUSH}
# words of the language are never names (manual 8.1)
RESERVED = set("""when after do and not then long net place pin chan counter const mutex home terminal
high low rise fall toggle release data od bit1 bit0 empty reload dec inc load shift push""".split())
# what str.splitlines() and some editors take for a line end, besides \n and \r\n
LINE_ENDS = "\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
PIN_INIT = {"z": (0, 0), "high": (1, 1), "low": (0, 1), "z1": (1, 0)}


# ------------------------------------------------------------ expressions
_TOKEN = re.compile(r"0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+|0+|[1-9][0-9]*|[A-Za-z_][\w.]*|//|\S", re.ASCII)


def eval_expr(text, lookup):
    """Integers (dec, 0x, 0b, 0o), names, + - * / ( ), unary minus; / and //
    are floor division; 2Q is 2*Q. web/js/pn.js has the same parser."""
    if re.search(r"/\s*(?!0[xXbBoO])[0-9]+[A-Za-z_]", text):   # N/2Q would read as (N/2)*Q
        raise AsmError(f"ambiguous {text.strip()!r}: write /(2*Q), or brackets")
    # 2Q -> 2*Q, only for a number that starts a token: not inside a name
    # (T0H) and not a 0x/0b/0o literal
    src = re.sub(r"(?<![\w.])(?!0[xXbBoO])([0-9]+)([A-Za-z_])", r"\1*\2", text.strip(), flags=re.ASCII)
    toks = _TOKEN.findall(src)[::-1]        # next token last

    def bad():
        raise AsmError(f"bad expression {text!r}")

    def atom():
        t = toks.pop() if toks else bad()
        if t == "(":
            v = total()
            if not toks or toks.pop() != ")": bad()
            return v
        if t == "-": return -atom()
        if t[0] in "0123456789": return int(t, 0)
        if t[0] == "_" or t[0].isalpha(): return lookup(t)
        bad()

    def product():
        v = atom()
        while toks and toks[-1] in ("*", "/", "//"):
            op, w = toks.pop(), atom()
            if op != "*" and w == 0: bad()
            v = v * w if op == "*" else v // w
        return v

    def total():
        v = product()
        while toks and toks[-1] in ("+", "-"):
            v = v + product() if toks.pop() == "+" else v - product()
        return v
    try:
        v = total()
    except RecursionError:
        bad()
    if toks: bad()
    return v


# ---------------------------------------------------------------- results
@dataclass
class RowSpec:
    line: int
    text: str
    IN: int = 0
    OUT: int = 0
    tests: list = field(default_factory=list)     # (idx, pol)
    pguards: list = field(default_factory=list)   # (pin, mode)
    cg: tuple = None
    dg: int = 0
    pacts: list = field(default_factory=list)
    ca: tuple = None
    chan: int = None
    da: int = 0
    delay: int = 0
    slot: int = None
    name: str = ""
    helper: bool = False    # added by an expansion: takes only private places


@dataclass
class Assembly:
    cfg: Config
    words: list
    rows: list            # RowSpec per slot or None
    places: list          # name per index or None
    pins: dict
    counters: dict
    channels: dict
    mutexes: list         # list of lists of place-index bitmasks
    marking: int = 0
    home: int = None      # `home {..}` marking bitmask (None: initial marking)
    terminals: list = field(default_factory=list)   # `terminal {..}` bitmasks
    notes: list = field(default_factory=list)       # things worth telling the author (text)

    def place_names(self, mask):
        """Place names in a marking bitmask, in index order."""
        return [n for i, n in enumerate(self.places) if n is not None and mask >> i & 1]

    @property
    def symbols(self):
        return {"places": self.places,
                "rows": [r.name if r else None for r in self.rows],
                "pins": self.pins, "counters": self.counters, "channels": self.channels}

    def writes(self):
        return image_writes(self.words, self.cfg)

    def dot(self):
        out = ["digraph net {", "  rankdir=LR;"]
        for i, p in enumerate(self.places):
            if p is not None:
                mark = "&bull;" if self.marking >> i & 1 else ""
                out.append(f'  p{i} [shape=circle,label="{p}\\n{mark}"];')
        for s, r in enumerate(self.rows):
            if r is None:
                continue
            lab = f"#{s}" + (f" after {r.delay}" if r.delay else "")
            out.append(f'  t{s} [shape=box,label="{lab}"];')
            for i in range(self.cfg.places):
                if r.IN >> i & 1: out.append(f"  p{i} -> t{s};")
                if r.OUT >> i & 1: out.append(f"  t{s} -> p{i};")
            for idx, pol in r.tests:
                out.append(f'  p{idx} -> t{s} [arrowhead={"odot" if pol else "none"},style=dashed];')
        out.append("}")
        return "\n".join(out)


# ------------------------------------------------------------- assembler
class _Asm:
    def __init__(self, cfg):
        self.cfg = cfg
        self.consts, self.places, self.counters = {}, {}, {}
        self.pins, self.chans = {}, {}
        self.marking = 0
        self.pin_out = self.pin_oe = 0
        self.reloads = [0] * cfg.counters
        self.chan_cfg = [0] * cfg.channels
        self.mutex_src = []
        self.home_src, self.terminal_src = [], []
        self.rows = []
        self.net = ""
        self.const_used = set()     # local names that a declaration looked up as globals
        self.pin_init, self.auto_ctrs = {}, {}
        self.hops = []              # (place bit, IN, OUT) of each `then` step
        self.rest = 0               # `after long` helper places marked while at rest
        self.long_rows = []
        self.notes = []

    def err(self, ln, msg):
        raise AsmError(f"line {ln}: {msg}")

    def name(self, n, ln, what):
        """A declared name that isn't a word of the language."""
        if not re.fullmatch(NAME, n):
            self.err(ln, f"bad {what} name {n!r}" + (" (write the * against the name)" if not n else ""))
        if n in RESERVED: self.err(ln, f"bad {what} name {n!r}: a word of the language")

    def set_net(self, ln, toks):
        """`net X` opens a section; `net` alone goes back to global names."""
        if len(toks) > 2: self.err(ln, "net takes one name")
        self.net = toks[1] if len(toks) > 1 else ""
        if self.net: self.name(self.net, ln, "net")

    def items(self, ln, text, sep):
        """The parts of a guard or action list; none may be missing."""
        out = [x.strip() for x in re.split(sep, text)]
        if "" in out: self.err(ln, f"an empty item in {text!r}")
        return out

    def local(self, name):
        return f"{self.net}.{name}" if self.net else name

    def find(self, table, name, ln, what):
        for key in (self.local(name), name):
            if key in table:
                return table[key]
        self.err(ln, f"unknown {what} {name!r}")

    def expr(self, text, ln):
        def look(n):
            if self.local(n) not in self.consts:
                self.const_used.add(self.local(n))
            return self.find(self.consts, n, ln, "constant")
        try:
            return eval_expr(text, look)
        except AsmError as e:
            if str(e).startswith("line "):    # from look(): already has the line
                raise
            self.err(ln, str(e))

    # pass 1: declarations
    def declare(self, ln, toks, line):
        kw = toks[0]
        cfg = self.cfg
        if kw == "const":
            m = re.match(rf"const\s+({NAME})\s*=\s*(.+)$", line)
            if not m: self.err(ln, "const NAME = EXPR")
            self.name(m[1], ln, "constant")
            n, v = self.local(m[1]), self.expr(m[2], ln)
            # every row sees the last value, also rows of a net linked earlier
            if self.consts.get(n, v) != v:
                self.err(ln, f"constant {n} declared twice, as {self.consts[n]} and {v}")
            if n in self.const_used and n not in self.consts:
                self.err(ln, f"constant {n} declared after a line that already used {m[1]!r}")
            self.consts[n] = v
        elif kw == "place":
            for t in toks[1:]:
                marked = t.endswith("*")
                t = t[:-1] if marked else t
                self.name(t, ln, "place")
                n = self.local(t)
                if n in self.places: self.err(ln, f"place {n} declared twice")
                idx = len(self.places)
                if idx >= cfg.places: self.err(ln, f"over budget: more than {cfg.places} places")
                self.places[n] = idx
                if marked: self.marking |= 1 << idx
        elif kw == "pin":
            m = re.match(rf"pin\s+({NAME})\s*=\s*(\S+)(?:\s+(\w+))?\s*$", line)
            if not m: self.err(ln, "pin NAME = INDEX [high|low|z|z1]")
            self.name(m[1], ln, "pin")
            i = self.expr(m[2], ln)
            if not 0 <= i < NPINS: self.err(ln, f"pin index {i} out of range")
            if self.pins.get(m[1], i) != i:
                self.err(ln, f"pin {m[1]} declared twice, as {self.pins[m[1]]} and {i}")
            self.pins[m[1]] = i
            if m[3]:
                if m[3] not in PIN_INIT: self.err(ln, f"bad pin init {m[3]}")
                if self.pin_init.setdefault(i, m[3]) != m[3]:
                    self.err(ln, f"pin {i} given two start levels, {self.pin_init[i]} and {m[3]}")
                o, e = PIN_INIT[m[3]]
                self.pin_out = (self.pin_out & ~(1 << i)) | (o << i)
                self.pin_oe = (self.pin_oe & ~(1 << i)) | (e << i)
        elif kw == "chan":
            m = re.match(rf"chan\s+({NAME})\s*=\s*(\S+)((?:\s+\S+)*)\s*$", line)
            if not m: self.err(ln, "chan NAME = INDEX [in PIN] [lsb|msb]")
            self.name(m[1], ln, "channel")
            k = self.expr(m[2], ln)
            if not 0 <= k < cfg.channels: self.err(ln, f"over budget: channel {k} (have {cfg.channels})")
            rest = m[3].split()
            kinds = ["in" if x == "in" else "order" for x in rest if x in ("in", "lsb", "msb")]
            if len(set(kinds)) != len(kinds):
                self.err(ln, "a channel takes one 'in PIN' and one of lsb, msb")
            v, j = 0, 0
            while j < len(rest):
                if rest[j] == "in" and j + 1 < len(rest):
                    v |= self.pin(rest[j + 1], ln); j += 2
                elif rest[j] in ("lsb", "msb"):
                    v |= 0x10 if rest[j] == "msb" else 0; j += 1
                elif rest[j] == "bridge":     # SPEC 1.5: PUSH feeds channel k^1's TX FIFO
                    if not cfg.bridge: self.err(ln, "bridge needs a config with the channel bridge")
                    if (k ^ 1) >= cfg.channels: self.err(ln, f"channel {k} has no bridge partner")
                    v |= C.CHAN_BRIDGE; j += 1
                else:
                    self.err(ln, f"bad chan option {rest[j]}")
            if self.chans.get(m[1], k) != k:
                self.err(ln, f"channel {m[1]} declared twice, as {self.chans[m[1]]} and {k}")
            if k in self.chans.values() and self.chan_cfg[k] != v:
                self.err(ln, f"channel {k} declared twice with different options")
            self.chans[m[1]] = k
            self.chan_cfg[k] = v
        elif kw == "counter":
            m = re.match(rf"counter\s+({NAME})(?:\s*=\s*(\S+))?(?:\s+reload\s+(.+))?\s*$", line)
            if not m: self.err(ln, "counter NAME [= INDEX] [reload EXPR]")
            self.name(m[1], ln, "counter")
            k = self.expr(m[2], ln) if m[2] else self._free_counter(ln)
            if not 0 <= k < cfg.counters: self.err(ln, f"over budget: counter {k} (have {cfg.counters})")
            n = self.local(m[1])
            if n in self.counters and (not m[2] or self.counters[n] != k):
                self.err(ln, f"counter {n} declared twice")
            if self.auto_ctrs.get(k, n) != n:
                self.err(ln, f"counter {k} is already taken by {self.auto_ctrs[k]}, which was given the "
                             "lowest free one; declare the counters with an index first")
            if not m[2]: self.auto_ctrs[k] = n
            r = self.expr(m[3], ln) if m[3] else 0      # no reload part means 0
            if not 0 <= r < (1 << cfg.counter_bits): self.err(ln, f"reload {r} does not fit")
            if k in self.counters.values() and self.reloads[k] != r:
                self.err(ln, f"counter {k} given two reload values, {self.reloads[k]} and {r}")
            self.counters[n] = k
            self.reloads[k] = r
        elif kw == "mutex":
            self.mutex_src.append((ln, self.net, line))
        elif kw == "home":
            self.home_src.append((ln, self.net, line))
        elif kw == "terminal":
            self.terminal_src.append((ln, self.net, line))
        else:
            self.err(ln, f"unknown statement {kw!r}")

    def _free_counter(self, ln):
        used = set(self.counters.values())
        for k in range(self.cfg.counters):
            if k not in used:
                return k
        self.err(ln, "over budget: no free counter")

    def pin(self, n, ln):
        if n in self.pins: return self.pins[n]
        self.err(ln, f"unknown pin {n!r}")

    def chan(self, n, ln):
        if n in self.chans: return self.chans[n]
        self.err(ln, f"unknown channel {n!r}")

    def place(self, n, ln):
        return self.find(self.places, n, ln, "place")

    def counter(self, n, ln):
        return self.find(self.counters, n, ln, "counter")

    # pass 2: rows
    def setchan(self, r, k, ln):
        if r.chan is not None and r.chan != k:
            self.err(ln, "a row has one channel field; two channels named")
        r.chan = k

    def actions(self, r, text, ln):
        for a in self.items(ln, text, ",") if text.strip() else []:
            t = a.split()
            if len(t) == 2 and t[0] in ("reload", "dec", "inc"):
                if r.ca: self.err(ln, "more than one counter action")
                if t[0] == "inc" and not self.cfg.ctr_inc:
                    self.err(ln, "inc needs a config with counter INC")
                r.ca = (self.counter(t[1], ln),
                        {"reload": C.CA_RELOAD, "dec": C.CA_DEC, "inc": C.CA_INC}[t[0]])
            elif len(t) == 2 and t[0] in DA_MODES:
                if r.da: self.err(ln, "more than one data action")
                self.setchan(r, self.chan(t[1], ln), ln); r.da = DA_MODES[t[0]]
            elif len(t) == 2 and t[1] in PA_MODES:
                r.pacts.append((self.pin(t[0], ln), PA_MODES[t[1]]))
            elif len(t) == 3 and t[1] in ("data", "od"):
                self.setchan(r, self.chan(t[2], ln), ln)
                r.pacts.append((self.pin(t[0], ln), C.PA_DATA if t[1] == "data" else C.PA_OD_DATA))
            else:
                self.err(ln, f"bad action {a!r}")
        if len(r.pacts) > 2:
            self.err(ln, "more than 2 pin actions (split them: do X high, Y low then Z high)")

    def helper(self, base, tag, ln, marked=False):
        """A new place for an expansion, after every declared one, so declared
        places keep their index. '~' cannot be typed, so no name can clash."""
        n = f"{base}~{tag}"
        k = 2
        while n in self.places:
            n = f"{base}~{tag}{k}"; k += 1
        idx = len(self.places)
        if idx >= self.cfg.places:
            self.err(ln, f"over budget: this row needs one more place (have {self.cfg.places})")
        self.places[n] = idx
        if marked: self.marking |= 1 << idx
        return idx

    def side(self, names, ln):
        """IN or OUT places. A place holds one token, so naming it twice can't mean two."""
        if names == ["-"]: return 0
        mask = 0
        for n in names:
            if n == "-": self.err(ln, "'-' stands alone, for no place")
            bit = 1 << self.place(n, ln)
            if mask & bit: self.err(ln, f"place {n} is named twice on one side of a row")
            mask |= bit
        return mask

    def base(self, mask):
        return next((n for n, i in self.places.items() if mask >> i & 1), "row")

    def check_long(self, r, ln):
        """`after long` is exactly `after`, or it is refused. A plain wait starts
        again when any enabling condition of its row fails for a clock (Model._enabled):
        IN places, test arcs, pin guards, counter guard, data guard, and a byte for `load`.
        The loop watches places and pin levels. It can't watch the others."""
        split = "; use two rows: wait in the first (A -> V after long N), and {} in the second (V -> B ..)"
        if r.cg:
            self.err(ln, "after long keeps its own count in the row's counter guard" + split.format("test the counter"))
        if r.dg:
            self.err(ln, "after long can't start again when a data guard changes" + split.format("test the data"))
        if r.da == C.DA_LOAD:
            self.err(ln, "after long can't start again when the byte to load arrives" + split.format("load"))
        if any(md in (C.PG_RISE, C.PG_FALL) for _, md in r.pguards):
            self.err(ln, "edge guards require delay 0")
        conds = [(i, C.TEST_READ) for i in range(self.cfg.places) if r.IN >> i & 1]
        if not conds: self.err(ln, "after long needs an IN place")
        conds += [t for t in dict.fromkeys(r.tests) if t not in conds]
        if len(conds) > 2:
            self.err(ln, "after long can watch 2 places, IN places and test arcs together, and this row has more"
                     + split.format("test the others"))
        return conds

    def expand_long(self, r, n, conds):
        """`after long N` -> a counter loop beside the row (netfmt.md section 11).
        The row's own places are only read while it waits. Clock 1 is the first on
        which the row's conditions hold: `start` fires on clock 1, the ticks take
        count*(k+1) clocks, the row then waits j and fires on clock
        2 + count*(k+1) + j = N+1. If a row in a lower slot takes the token on that very
        clock and the conditions still hold on the next, a plain wait starts again,
        with that next clock as clock 1: `again` does the same."""
        cfg, ln = self.cfg, r.line
        full, most = 1 << cfg.delay_bits, (1 << cfg.counter_bits) - 1
        for k in range(full - 1, 0, -1):
            count = max(1, -((full - 1 - n) // (k + 1)))    # least count with j <= full-2
            j = n - 1 - count * (k + 1)
            if j >= 1: break
        if j < 1 or count > most:
            self.err(ln, f"delay {n} is too long for one counter (at most {(most + 1) * full - 1})")
        shared = any(o is not r and o.IN & r.IN for o in self.rows)
        ctr = self._free_counter(ln)
        name = self.base(r.IN)
        self.counters[f"{name}~n{ctr}"] = ctr
        self.reloads[ctr] = count
        z = 1 << self.helper(name, "rest", ln, marked=True)
        t = 1 << self.helper(name, "wait", ln)
        self.rest |= z
        same = dict(tests=conds, pguards=r.pguards)

        def row(what, i, o, **kw):
            return RowSpec(ln, r.text, IN=i, OUT=o, name=f"{r.name} [long wait: {what}]", helper=True, **kw)
        out = [row("start", z, t, **same, ca=(ctr, C.CA_RELOAD)),
               row("tick", t, t, **same, cg=(ctr, C.CG_NONZERO), ca=(ctr, C.CA_DEC), delay=k)]
        if shared:
            out.append(row("again", t, t, **same, cg=(ctr, C.CG_ZERO), ca=(ctr, C.CA_RELOAD), delay=j + 1))
        out += [row("cancel", t, z, tests=[(i, C.TEST_READ if pol else C.TEST_INHIBIT)])
                for i, pol in conds]
        out += [row("cancel", t, z, pguards=[(p, C.PG_LOW if md == C.PG_HIGH else C.PG_HIGH)])
                for p, md in dict.fromkeys(r.pguards)]
        r.IN |= t; r.OUT |= z
        r.cg, r.delay = (ctr, C.CG_ZERO), j
        self.notes.append(f"line {ln}: after long {n} uses counter {ctr}, 2 places and {len(out) + 1} rows "
                          f"({3 if shared else 2} timed)")
        return out

    def row(self, ln, line):
        m = re.match(r"^(?:@(\d+)\s+)?(.*?)->(.*)$", line)
        r = RowSpec(ln, line.strip())
        if m[1] is not None: r.slot = int(m[1])
        ins = m[2].split()
        rest = m[3]
        parts = re.split(r"\b(when|after|do)\b", rest)
        outs, clauses = parts[0].split(), {}
        for i in range(1, len(parts), 2):
            if parts[i] in clauses: self.err(ln, f"two '{parts[i]}' clauses")
            clauses[parts[i]] = parts[i + 1].strip()
        r.IN, r.OUT = self.side(ins, ln), self.side(outs, ln)
        for w in ("when", "do"):
            if w in clauses and not clauses[w]: self.err(ln, f"nothing after {w!r}")
        long = None
        if "after" in clauses:
            m = re.match(r"long\s+(.+)$", clauses["after"])
            if m: long = self.expr(m[1], ln)
            r.delay = self.expr(clauses["after"], ln) if long is None else long
            fits = r.delay < (1 << self.cfg.delay_bits)
            if long is not None and fits: long = None       # an ordinary wait
            if r.delay < 0 or long is None and not fits:
                self.err(ln, f"delay {r.delay} does not fit {self.cfg.delay_bits} bits"
                             + (" (a longer wait: after long N)" if r.delay > 0 else ""))
        if not r.IN:
            self.notes.append(f"line {ln}: this row has no IN place, so it never fires")
        if not outs:
            self.notes.append(f"line {ln}: nothing after '->', so the token is removed ('-' says so)")

        for g in self.items(ln, clauses["when"], r",|\band\b") if "when" in clauses else []:
            t = g.split()
            if len(t) == 2 and t[0] == "not":
                r.tests.append((self.place(t[1], ln), C.TEST_INHIBIT))
            elif len(t) == 1:
                r.tests.append((self.place(t[0], ln), C.TEST_READ))
            elif len(t) == 2 and t[1] in PG_MODES and t[0] in self.pins:
                r.pguards.append((self.pin(t[0], ln), PG_MODES[t[1]]))
            elif len(t) == 2 and t[1] in DG_MODES:
                if r.dg: self.err(ln, "more than one data guard")
                self.setchan(r, self.chan(t[0], ln), ln); r.dg = DG_MODES[t[1]]
            elif len(t) == 3 and t[1] in ("==", "!="):
                if r.cg: self.err(ln, "more than one counter guard")
                if self.expr(t[2], ln) != 0: self.err(ln, "counter guards compare with 0 only")
                r.cg = (self.counter(t[0], ln), C.CG_ZERO if t[1] == "==" else C.CG_NONZERO)
            else:
                self.err(ln, f"bad guard {g!r}")
        groups = re.split(r"(?<!\S)then(?!\S)", clauses.get("do", ""))
        if len(groups) > 1 and not all(g.strip(" ,") for g in groups):
            self.err(ln, "'then' needs actions on both sides")
        self.actions(r, groups[0], ln)
        if len(r.tests) > 2: self.err(ln, "more than 2 test arcs")
        if len(r.pguards) > 2: self.err(ln, "more than 2 pin guards")
        if r.delay and any(md in (C.PG_RISE, C.PG_FALL) for _, md in r.pguards):
            self.err(ln, "edge guards require delay 0")
        r.name = (self.net + ": " if self.net else "") + " ".join(ins) + " -> " + " ".join(outs)
        chain = []
        if len(groups) > 1:                 # do A then B: one more row, one clock later
            first, last_out, prev = r.IN, r.OUT, r
            for g in groups[1:]:
                bit = 1 << self.helper(self.base(first), "then", ln)
                self.hops.append((bit, first, last_out))
                c = RowSpec(ln, r.text, IN=bit, OUT=last_out, name=f"{r.name} [then {len(chain) + 1}]", helper=True)
                self.actions(c, g, ln)
                prev.OUT = bit
                chain.append(c)
                prev = c
        if long is not None: self.long_rows.append((r, long, self.check_long(r, ln)))
        self.rows += [r] + chain

    def place_rows(self):
        cfg = self.cfg
        slots = [None] * cfg.rows
        for r in self.rows:
            if r.slot is None: continue
            if not 0 <= r.slot < cfg.rows: self.err(r.line, f"slot {r.slot} out of range")
            if r.delay and r.slot >= cfg.timed: self.err(r.line, f"slot {r.slot} is not a timed row")
            if slots[r.slot]: self.err(r.line, f"slot {r.slot} used twice")
            slots[r.slot] = r
        # delayed rows, then the others; helpers last, so every written row gets the
        # slot it would have without them, and wins and loses the same ties
        for helper in (False, True):
            for timed in (True, False):
                free = [i for i in range(cfg.timed) if slots[i] is None]
                if not timed:   # delay-0 rows: immediate slots first, then spare timed slots
                    free = [i for i in range(cfg.timed, cfg.rows) if slots[i] is None] + free
                for r in self.rows:
                    if r.slot is None and bool(r.delay) == timed and r.helper == helper:
                        if not free:
                            kind = "timed" if timed else "free"
                            self.err(r.line, f"over budget: no {kind} row left")
                        r.slot = free.pop(0)
                        slots[r.slot] = r
        return slots


def encode_row(r, cfg):
    f = row_fields(cfg)
    v = 0

    def put(n, x):
        nonlocal v
        off, w = f[n]
        assert 0 <= x < (1 << w), (n, x)
        v |= x << off

    put("IN", r.IN); put("OUT", r.OUT)
    for i, (idx, pol) in enumerate(r.tests):
        put(f"T{i}_IDX", idx); put(f"T{i}_VALID", 1); put(f"T{i}_POL", pol)
    for i, (pin, md) in enumerate(r.pguards):
        put(f"PG{i}_PIN", pin); put(f"PG{i}_MODE", md)
    if r.cg: put("CG_CTR", r.cg[0]); put("CG_MODE", r.cg[1])
    put("DG_MODE", r.dg)
    for i, (pin, md) in enumerate(r.pacts):
        put(f"PA{i}_PIN", pin); put(f"PA{i}_MODE", md)
    if r.ca: put("CA_CTR", r.ca[0]); put("CA_MODE", r.ca[1])
    put("DA_CHAN", r.chan or 0); put("DA_MODE", r.da)
    put("DELAY", r.delay)
    return [(v >> (16 * k)) & 0xFFFF for k in range(cfg.row_words)]


def _lines(texts):
    if isinstance(texts, str):
        texts = [texts]
    ln = 0
    for t in texts:
        yield ln + 1, None, "net"    # each text starts global... unless it says net
        lines = re.split(r"\r\n|\n", t)
        for line in lines[:-1] if lines[-1] == "" else lines:
            ln += 1
            # a comment must end where the reader sees it end
            hidden = re.search(f"[{LINE_ENDS}]", line)
            if hidden:
                raise AsmError(f"line {ln}: a hidden line break, character U+{ord(hidden[0]):04X}")
            line = line.split("#", 1)[0].strip(" \t")
            if re.search(r"[^\t -~]", line):        # the same text means the same in every tool
                raise AsmError(f"line {ln}: only plain ASCII text outside comments")
            if line:
                yield ln, line, None


def assemble_full(text, cfg: Config = C.DEFAULT) -> Assembly:
    a = _Asm(cfg)
    lines = list(_lines(text))
    for ln, line, reset in lines:                 # pass 1
        if reset: a.net = ""; continue
        toks = line.split()
        if toks[0] == "net":
            a.set_net(ln, toks)
        elif "->" not in line:
            a.declare(ln, toks, line)
    for ln, line, reset in lines:                 # pass 2
        if reset: a.net = ""; continue
        toks = line.split()
        if toks[0] == "net":
            a.set_net(ln, toks)
        elif "->" in line:
            a.row(ln, line)
    more = [a.expand_long(*x) for x in a.long_rows]     # once every row is known
    a.rows += [h for hs in more for h in hs]

    def markings(ln, line):
        """{P Q ..} {..} -> bitmasks. A repeated name is refused: it means the
        same set, so it is nearly always a slip for another place, and then the
        checker would prove less than the author thinks."""
        if re.sub(r"\{[^{}]*\}", "", line.split(None, 1)[1] if len(line.split()) > 1 else "").strip():
            a.err(ln, "markings are written {P Q ...}")
        out = []
        for g in re.findall(r"\{([^{}]*)\}", line):
            mask = 0
            for n in g.split():
                bit = 1 << a.place(n, ln)
                if mask & bit: a.err(ln, f"place {n} is named twice in one {{..}}")
                mask |= bit
            out.append(mask)
        return out
    mutexes = []
    for ln, net, line in a.mutex_src:
        a.net = net
        groups = markings(ln, line)
        if len(groups) < 2: a.err(ln, "mutex needs two or more {..} groups")
        if 0 in groups: a.err(ln, "mutex has an empty {} group, which can never be marked")
        for bit, i, o in a.hops:    # between two `then` steps the token counts as arrived in OUT,
            side = o if any(g & o for g in groups) else i   # or as still in IN if OUT isn't named
            groups = [g | bit if g & side else g for g in groups]
        mutexes.append(groups)
    home = None
    for ln, net, line in a.home_src:
        a.net = net
        ms = markings(ln, line)
        if len(ms) != 1: a.err(ln, "home takes one {..} marking")
        if home is not None: a.err(ln, "home given twice")
        home = ms[0] | a.rest
    terminals = []
    for ln, net, line in a.terminal_src:
        a.net = net
        ms = markings(ln, line)
        if not ms: a.err(ln, "terminal needs one or more {..} markings")
        terminals += [m for m in (x | a.rest for x in ms) if m not in terminals]
    slots = a.place_rows()
    lay = image_layout(cfg)
    words = [0] * lay["_end"]
    W = cfg.row_words
    for s, r in enumerate(slots):
        if r:
            words[lay["ROWS"] + s * W: lay["ROWS"] + (s + 1) * W] = encode_row(r, cfg)
    for k in range(cfg.mark_words):
        words[lay["MARK"] + k] = (a.marking >> (16 * k)) & 0xFFFF
    for k in range(cfg.counters):
        words[lay["RELOAD"] + k] = a.reloads[k]
    for k in range(cfg.channels):
        words[lay["CHAN_CFG"] + k] = a.chan_cfg[k]
    words[lay["PIN_OUT"]] = a.pin_out
    words[lay["PIN_OE"]] = a.pin_oe
    names = [None] * cfg.places
    for n, i in a.places.items():
        names[i] = n
    return Assembly(cfg, words, slots, names, dict(a.pins),
                    dict(a.counters), dict(a.chans), mutexes, a.marking,
                    home, terminals, a.notes)


def assemble(text, cfg: Config = C.DEFAULT):
    """Text (or list of texts, linked) -> flat config image words."""
    return assemble_full(text, cfg).words


def check_image(words, cfg):
    """An image only means something with the sizes it was assembled for."""
    want = image_layout(cfg)["_end"]
    if len(words) != want:
        raise AsmError(f"image is {len(words)} words, but config {cfg.name!r} has {want}: "
                       "was it assembled for another preset?")


def image_writes(words, cfg: Config = C.DEFAULT):
    """Host register writes [(addr, [words...])] that load an image. ROW_DATA
    and D_FIFO are stream ports (no address increment)."""
    check_image(words, cfg)
    rm, lay = regmap(cfg), image_layout(cfg)
    w = [(rm["CTRL"], [0]), (rm["ROW_SEL"], [0]),
         (rm["ROW_DATA"], list(words[lay["ROWS"]:lay["ROWS"] + cfg.rows * cfg.row_words])),
         (rm["MARK"], list(words[lay["MARK"]:lay["MARK"] + cfg.mark_words])),
         (rm["COUNTER"], list(words[lay["RELOAD"]:lay["RELOAD"] + cfg.counters]))]
    for k in range(cfg.channels):
        w.append((rm["CHAN"] + 2 * k, [words[lay["CHAN_CFG"] + k]]))
    w.append((rm["PIN_OUT"], [words[lay["PIN_OUT"]], words[lay["PIN_OE"]]]))
    return w


def breakpoint_writes(cfg: Config, places=0, rows=0):
    """Host writes [(addr, [words])] that arm a breakpoint (SPEC 1.5): RUN
    clears on the edge where a firing row puts a token into a place in the
    `places` mask, or a row in the `rows` mask fires. 0, 0 disarms."""
    if not cfg.breakpoint:
        raise AsmError("this config has no breakpoint registers")
    rm = regmap(cfg)
    return [(rm["BP_PLACE"], [(places >> (16 * k)) & 0xFFFF for k in range(cfg.mark_words)]),
            (rm["BP_ROW"], [(rows >> (16 * k)) & 0xFFFF for k in range(cfg.fired_words)])]


# ---------------------------------------------------------- disassembler
def disassemble(words, cfg: Config = C.DEFAULT):
    from .model import decode_row
    check_image(words, cfg)
    lay = image_layout(cfg)
    W = cfg.row_words
    L = ["# disassembled", f"# config: P={cfg.places} R={cfg.rows} T={cfg.timed} "
         f"C={cfg.counters} K={cfg.channels} D={cfg.fifo_depth}"]
    mark = sum(words[lay["MARK"] + k] << (16 * k) for k in range(cfg.mark_words))
    L.append("place " + " ".join(f"p{i}" + ("*" if mark >> i & 1 else "")
                                 for i in range(cfg.places)))
    out, oe = words[lay["PIN_OUT"]], words[lay["PIN_OE"]]
    inv = {v: k for k, v in PIN_INIT.items()}
    for i in range(NPINS):
        L.append(f"pin P{i} = {i} {inv[(out >> i & 1, oe >> i & 1)]}")
    for k in range(cfg.counters):
        L.append(f"counter c{k} = {k} reload {words[lay['RELOAD'] + k]}")
    for k in range(cfg.channels):
        v = words[lay["CHAN_CFG"] + k]
        L.append(f"chan D{k} = {k} in P{v & 0xF} {'msb' if v & 0x10 else 'lsb'}"
                 + (" bridge" if cfg.bridge and v & C.CHAN_BRIDGE else ""))
    rpg = {v: k for k, v in PG_MODES.items()}
    rpa = {v: k for k, v in PA_MODES.items()}
    rdg = {v: k for k, v in DG_MODES.items()}
    rda = {v: k for k, v in DA_MODES.items()}
    for s in range(cfg.rows):
        rw = words[lay["ROWS"] + s * W: lay["ROWS"] + (s + 1) * W]
        if s >= cfg.timed:
            from .model import row_to_int
            off, dw = row_fields(cfg)["DELAY"]
            if row_to_int(rw) & ~(((1 << dw) - 1) << off) == 0:
                continue
        elif not any(rw):
            continue
        r = decode_row(rw, cfg, s < cfg.timed)
        ps = lambda m: " ".join(f"p{i}" for i in range(cfg.places) if m >> i & 1) or "-"
        g = [("not " if pol else "") + f"p{idx}" for idx, pol in r.tests]
        g += [f"P{pin} {rpg[md]}" for pin, md in r.pguards]
        if r.cg and r.cg[1] not in (C.CG_ZERO, C.CG_NONZERO):
            raise AsmError(f"row {s}: counter guard mode {r.cg[1]} (never true) has no text form")
        if r.cg: g.append(f"c{r.cg[0]} {'==' if r.cg[1] == C.CG_ZERO else '!='} 0")
        if r.dg: g.append(f"D{r.chan} {rdg[r.dg]}")
        a = []
        for pin, md in r.pacts:
            if md == C.PA_DATA: a.append(f"P{pin} data D{r.chan}")
            elif md == C.PA_OD_DATA: a.append(f"P{pin} od D{r.chan}")
            else: a.append(f"P{pin} {rpa[md]}")
        if r.ca and (r.ca[1] != C.CA_INC or cfg.ctr_inc):
            a.append(f"{ {C.CA_RELOAD: 'reload', C.CA_DEC: 'dec', C.CA_INC: 'inc'}[r.ca[1]]} c{r.ca[0]}")
        if r.da: a.append(f"{rda[r.da]} D{r.chan}")
        line = f"@{s} {ps(r.IN)} -> {ps(r.OUT)}"
        if g: line += " when " + ", ".join(g)
        if r.delay: line += f" after {r.delay}"
        if a: line += " do " + ", ".join(a)
        L.append(line)
    return "\n".join(L) + "\n"
