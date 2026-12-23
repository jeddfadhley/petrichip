"""pnasm: PetriChip net assembler / disassembler (format: netfmt.md)."""
import ast
import operator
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
PIN_INIT = {"z": (0, 0), "high": (1, 1), "low": (0, 1), "z1": (1, 0)}


# ------------------------------------------------------------ expressions
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.FloorDiv: operator.floordiv, ast.Div: operator.floordiv}


def eval_expr(text, lookup):
    # 2Q -> 2*Q, only for a number that starts a token: not inside a name
    # (T0H) and not a 0x/0b/0o literal
    src = re.sub(r"(?<![\w.])(?!0[xXbBoO])(\d+)([A-Za-z_])", r"\1*\2", text.strip())
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError:
        raise AsmError(f"bad expression {text!r}")

    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, int): return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS: return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub): return -ev(n.operand)
        if isinstance(n, ast.Name): return lookup(n.id)
        if isinstance(n, ast.Attribute):
            return lookup(ast.unparse(n))
        raise AsmError(f"bad expression {text!r}")
    return ev(tree)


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

    def err(self, ln, msg):
        raise AsmError(f"line {ln}: {msg}")

    def local(self, name):
        return f"{self.net}.{name}" if self.net else name

    def find(self, table, name, ln, what):
        for key in (self.local(name), name):
            if key in table:
                return table[key]
        self.err(ln, f"unknown {what} {name!r}")

    def expr(self, text, ln):
        def look(n):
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
            self.consts[self.local(m[1])] = self.expr(m[2], ln)
        elif kw == "place":
            for t in toks[1:]:
                marked = t.endswith("*")
                n = self.local(t.rstrip("*"))
                if n in self.places: self.err(ln, f"place {n} declared twice")
                idx = len(self.places)
                if idx >= cfg.places: self.err(ln, f"over budget: more than {cfg.places} places")
                self.places[n] = idx
                if marked: self.marking |= 1 << idx
        elif kw == "pin":
            m = re.match(rf"pin\s+({NAME})\s*=\s*(\S+)(?:\s+(\w+))?\s*$", line)
            if not m: self.err(ln, "pin NAME = INDEX [high|low|z|z1]")
            i = self.expr(m[2], ln)
            if not 0 <= i < NPINS: self.err(ln, f"pin index {i} out of range")
            self.pins[m[1]] = i
            if m[3]:
                if m[3] not in PIN_INIT: self.err(ln, f"bad pin init {m[3]}")
                o, e = PIN_INIT[m[3]]
                self.pin_out = (self.pin_out & ~(1 << i)) | (o << i)
                self.pin_oe = (self.pin_oe & ~(1 << i)) | (e << i)
        elif kw == "chan":
            m = re.match(rf"chan\s+({NAME})\s*=\s*(\S+)((?:\s+\S+)*)\s*$", line)
            if not m: self.err(ln, "chan NAME = INDEX [in PIN] [lsb|msb]")
            k = self.expr(m[2], ln)
            if not 0 <= k < cfg.channels: self.err(ln, f"over budget: channel {k} (have {cfg.channels})")
            rest = m[3].split()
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
            self.chans[m[1]] = k
            self.chan_cfg[k] = v
        elif kw == "counter":
            m = re.match(rf"counter\s+({NAME})(?:\s*=\s*(\S+))?(?:\s+reload\s+(.+))?\s*$", line)
            if not m: self.err(ln, "counter NAME [= INDEX] [reload EXPR]")
            k = self.expr(m[2], ln) if m[2] else self._free_counter(ln)
            if not 0 <= k < cfg.counters: self.err(ln, f"over budget: counter {k} (have {cfg.counters})")
            self.counters[self.local(m[1])] = k
            if m[3]:
                r = self.expr(m[3], ln)
                if not 0 <= r < (1 << cfg.counter_bits): self.err(ln, f"reload {r} does not fit")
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
        for n in ins:
            if n != "-": r.IN |= 1 << self.place(n, ln)
        for n in outs:
            if n != "-": r.OUT |= 1 << self.place(n, ln)
        if "after" in clauses:
            r.delay = self.expr(clauses["after"], ln)
            if not 0 <= r.delay < (1 << self.cfg.delay_bits):
                self.err(ln, f"delay {r.delay} does not fit {self.cfg.delay_bits} bits")

        def setchan(k):
            if r.chan is not None and r.chan != k:
                self.err(ln, "a row has one channel field; two channels named")
            r.chan = k

        for g in filter(None, (s.strip() for s in re.split(r",|\band\b", clauses.get("when", "")))):
            t = g.split()
            if len(t) == 2 and t[0] == "not":
                r.tests.append((self.place(t[1], ln), C.TEST_INHIBIT))
            elif len(t) == 1:
                r.tests.append((self.place(t[0], ln), C.TEST_READ))
            elif len(t) == 2 and t[1] in PG_MODES and t[0] in self.pins:
                r.pguards.append((self.pin(t[0], ln), PG_MODES[t[1]]))
            elif len(t) == 2 and t[1] in DG_MODES:
                if r.dg: self.err(ln, "more than one data guard")
                setchan(self.chan(t[0], ln)); r.dg = DG_MODES[t[1]]
            elif len(t) == 3 and t[1] in ("==", "!="):
                if r.cg: self.err(ln, "more than one counter guard")
                if self.expr(t[2], ln) != 0: self.err(ln, "counter guards compare with 0 only")
                r.cg = (self.counter(t[0], ln), C.CG_ZERO if t[1] == "==" else C.CG_NONZERO)
            else:
                self.err(ln, f"bad guard {g!r}")
        for a in filter(None, (s.strip() for s in clauses.get("do", "").split(","))):
            t = a.split()
            if len(t) == 2 and t[0] in ("reload", "dec", "inc"):
                if r.ca: self.err(ln, "more than one counter action")
                if t[0] == "inc" and not self.cfg.ctr_inc:
                    self.err(ln, "inc needs a config with counter INC")
                r.ca = (self.counter(t[1], ln),
                        {"reload": C.CA_RELOAD, "dec": C.CA_DEC, "inc": C.CA_INC}[t[0]])
            elif len(t) == 2 and t[0] in DA_MODES:
                if r.da: self.err(ln, "more than one data action")
                setchan(self.chan(t[1], ln)); r.da = DA_MODES[t[0]]
            elif len(t) == 2 and t[1] in PA_MODES:
                r.pacts.append((self.pin(t[0], ln), PA_MODES[t[1]]))
            elif len(t) == 3 and t[1] in ("data", "od"):
                setchan(self.chan(t[2], ln))
                r.pacts.append((self.pin(t[0], ln), C.PA_DATA if t[1] == "data" else C.PA_OD_DATA))
            else:
                self.err(ln, f"bad action {a!r}")
        if len(r.tests) > 2: self.err(ln, "more than 2 test arcs")
        if len(r.pguards) > 2: self.err(ln, "more than 2 pin guards")
        if len(r.pacts) > 2: self.err(ln, "more than 2 pin actions")
        if r.delay and any(md in (C.PG_RISE, C.PG_FALL) for _, md in r.pguards):
            self.err(ln, "edge guards require delay 0")
        r.name = (self.net + ": " if self.net else "") + " ".join(ins) + " -> " + " ".join(outs)
        self.rows.append(r)

    def place_rows(self):
        cfg = self.cfg
        slots = [None] * cfg.rows
        for r in self.rows:
            if r.slot is None: continue
            if not 0 <= r.slot < cfg.rows: self.err(r.line, f"slot {r.slot} out of range")
            if r.delay and r.slot >= cfg.timed: self.err(r.line, f"slot {r.slot} is not a timed row")
            if slots[r.slot]: self.err(r.line, f"slot {r.slot} used twice")
            slots[r.slot] = r
        for timed in (True, False):
            free = [i for i in range(cfg.timed) if slots[i] is None]
            if not timed:   # delay-0 rows: immediate slots first, then spare timed slots
                free = [i for i in range(cfg.timed, cfg.rows) if slots[i] is None] + free
            for r in self.rows:
                if r.slot is None and bool(r.delay) == timed:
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
        for line in t.splitlines():
            ln += 1
            line = line.split("#", 1)[0].strip()
            if line:
                yield ln, line, None


def assemble_full(text, cfg: Config = C.DEFAULT) -> Assembly:
    a = _Asm(cfg)
    lines = list(_lines(text))
    for ln, line, reset in lines:                 # pass 1
        if reset: a.net = ""; continue
        toks = line.split()
        if toks[0] == "net":
            a.net = toks[1] if len(toks) > 1 else ""
        elif "->" not in line:
            a.declare(ln, toks, line)
    for ln, line, reset in lines:                 # pass 2
        if reset: a.net = ""; continue
        toks = line.split()
        if toks[0] == "net":
            a.net = toks[1] if len(toks) > 1 else ""
        elif "->" in line:
            a.row(ln, line)
    mutexes = []
    for ln, net, line in a.mutex_src:
        a.net = net
        groups = re.findall(r"\{([^}]*)\}", line)
        if len(groups) < 2: a.err(ln, "mutex needs two or more {..} groups")
        mutexes.append([sum(1 << a.place(n, ln) for n in g.split()) for g in groups])
    def markings(ln, line):
        if re.sub(r"\{[^}]*\}", "", line.split(None, 1)[1] if " " in line else "").strip():
            a.err(ln, "markings are written {P Q ...}")
        return [sum(1 << a.place(n, ln) for n in g.split())
                for g in re.findall(r"\{([^}]*)\}", line)]
    home = None
    for ln, net, line in a.home_src:
        a.net = net
        ms = markings(ln, line)
        if len(ms) != 1: a.err(ln, "home takes one {..} marking")
        if home is not None: a.err(ln, "home given twice")
        home = ms[0]
    terminals = []
    for ln, net, line in a.terminal_src:
        a.net = net
        ms = markings(ln, line)
        if not ms: a.err(ln, "terminal needs one or more {..} markings")
        terminals += [m for m in ms if m not in terminals]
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
                    home, terminals)


def assemble(text, cfg: Config = C.DEFAULT):
    """Text (or list of texts, linked) -> flat config image words."""
    return assemble_full(text, cfg).words


def image_writes(words, cfg: Config = C.DEFAULT):
    """Host register writes [(addr, [words...])] that load an image. ROW_DATA
    and D_FIFO are stream ports (no address increment)."""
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
