"""pncheck: explicit-state property checker for PetriChip nets (SPEC section 3).

Abstraction (SPEC 1.3 with timing, pins, data and FIFOs made free):

* State = (marking, counter values). Markings are bitmasks over places.
* A row is *abstractly enabled* when its IN places are marked, its read arcs
  hold, its inhibitor arcs are clear and its counter guard holds on the
  tracked counter value. Pin guards, data guards, TX-FIFO state (LOAD) and
  DELAY are free: any of them may be satisfied on any clock.
* Because readiness is free, any subset R of enabled rows may be ready on a
  clock. The chip fires f(R) = rows of R with no lower-numbered ready row
  sharing an IN place. f(R) always has pairwise disjoint IN sets, and any such
  set F is f(F). So a step is any non-empty set of enabled rows with pairwise
  disjoint IN sets whose free guards can hold together (same pin can't be
  high and low on one clock, etc.). This is exactly the chip's step relation
  with timing and priority forgotten, so it over-approximates the chip.
* Step effect: M' = (M & ~consumed) | produced. Counter actions: RELOAD sets
  the reload value, DEC subtracts one (wraps at 0 by default; see
  notes/QUESTIONS-B.md). A counter whose reload value is unknown is free.

Soundness: every chip behaviour (from reset, without host TOKEN_SET/CLR or
MARK writes while running) is a behaviour of the abstraction. So a PASS on a
safety property (1-safety, no PINCLASH, mutex, no counter or channel clash) holds for the
chip. A FAIL is a real abstract path but may be a false alarm: the path may
need pin, data or timing behaviour the chip or the world never produces.
Deadlock and home-state results are about the abstraction only: a dead
marking is dead under every pin/data valuation (so a FAIL is real if the
marking is really reachable), while "waits on a pin" is reported as a wait,
not a deadlock. Home-state PASS does not prove the chip returns home, since
the outside world may never supply the needed pin events. Timing is not
checked. If the state bound is hit, unproved properties are INCOMPLETE.

Input: a `Net` (below). `from_model(obj)` adapts the assembler's objects by duck
typing until sw/petri/netfmt.md fixes the format.
"""

from __future__ import annotations

import argparse
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Optional

# ---------------------------------------------------------------- sizes

try:  # Config (sw/petri/config.py); DEFAULT is the shipping preset
    from petri.config import DEFAULT as _Config  # type: ignore
except Exception:  # pragma: no cover - fallback if config is absent
    _Config = None


@dataclass(frozen=True)
class Sizes:
    places: int = 32
    rows: int = 48
    timed_rows: int = 32
    counters: int = 4
    channels: int = 2
    pins: int = 16
    counter_bits: int = 8

    @classmethod
    def default(cls) -> "Sizes":
        return cls() if _Config is None else cls.from_config(_Config)

    @classmethod
    def from_config(cls, c) -> "Sizes":
        """Take sizes from a petri.config.Config (or any object with them)."""
        kw = {}
        for f, names in (("places", ("places", "n_places", "PLACES")),
                         ("rows", ("rows", "n_rows", "ROWS")),
                         ("timed_rows", ("timed", "timed_rows", "n_timed")),
                         ("counters", ("counters", "n_counters", "COUNTERS")),
                         ("channels", ("channels", "n_channels", "CHANNELS")),
                         ("pins", ("pins", "n_pins", "PINS")),
                         ("counter_bits", ("counter_bits", "COUNTER_BITS"))):
            for n in names:
                v = getattr(c, n, None)
                if isinstance(v, int):
                    kw[f] = v
                    break
        return cls(**kw)


# ---------------------------------------------------------------- net model

PIN_GUARDS = ("high", "low", "rise", "fall")
PIN_ACTIONS = ("high", "low", "toggle", "data", "release", "od_data")
DATA_GUARDS = ("one", "zero", "tx_empty")
DATA_ACTIONS = ("load", "shift", "push")
COUNTER_GUARDS = ("zero", "nonzero")
COUNTER_ACTIONS = ("reload", "dec", "inc")   # inc: SPEC 1.5 ctr_inc


@dataclass
class Row:
    name: str
    inp: tuple = ()                 # place names consumed
    out: tuple = ()                 # place names produced
    read: tuple = ()                # read arcs (token needed, kept)
    inhibit: tuple = ()             # inhibitor arcs (no token allowed)
    pin_guards: tuple = ()          # ((pin, mode), ...) mode in PIN_GUARDS
    counter_guard: Optional[tuple] = None   # (counter, "zero"|"nonzero")
    data_guard: Optional[tuple] = None      # (chan, mode) mode in DATA_GUARDS
    pin_actions: tuple = ()         # ((pin, action), ...)
    counter_action: Optional[tuple] = None  # (counter, "reload"|"dec")
    data_action: Optional[tuple] = None     # (chan, action)
    delay: int = 0
    index: Optional[int] = None     # chip row number (priority); default order


@dataclass
class Net:
    places: list
    rows: list
    initial: Iterable = ()
    counters: dict = field(default_factory=dict)   # name -> reload or None (free)
    counter_init: dict = field(default_factory=dict)  # name -> reset value (default 0)
    mutex: list = field(default_factory=list)       # list of list-of-groups
    home: Optional[Iterable] = None                 # home marking; default initial
    terminal: list = field(default_factory=list)    # markings allowed to be dead
    name: str = "net"


def _get(obj, *names, default=None):
    for n in names:
        if isinstance(obj, dict) and n in obj:
            return obj[n]
        if hasattr(obj, n):
            return getattr(obj, n)
    return default


def from_model(obj) -> Net:
    """Best-effort adapter from the assembler's parsed net (dict or object)."""
    if isinstance(obj, Net):
        return obj
    rows = []
    for i, r in enumerate(_get(obj, "rows", "transitions", default=[])):
        if isinstance(r, Row):
            rows.append(r)
            continue
        rows.append(Row(
            name=str(_get(r, "name", default=f"r{i}")),
            inp=tuple(_get(r, "inp", "IN", "in_places", "inputs", default=())),
            out=tuple(_get(r, "out", "OUT", "out_places", "outputs", default=())),
            read=tuple(_get(r, "read", "read_arcs", default=())),
            inhibit=tuple(_get(r, "inhibit", "inhibitor", "inhibitors", default=())),
            pin_guards=tuple(tuple(x) for x in _get(r, "pin_guards", "pg", default=())),
            counter_guard=_get(r, "counter_guard", "cg"),
            data_guard=_get(r, "data_guard", "dg"),
            pin_actions=tuple(tuple(x) for x in _get(r, "pin_actions", "pa", default=())),
            counter_action=_get(r, "counter_action", "ca"),
            data_action=_get(r, "data_action", "da"),
            delay=int(_get(r, "delay", default=0) or 0),
            index=_get(r, "index"),
        ))
    return Net(
        places=list(_get(obj, "places", default=[])),
        rows=rows,
        initial=list(_get(obj, "initial", "marking", "init", default=[])),
        counters=dict(_get(obj, "counters", default={}) or {}),
        counter_init=dict(_get(obj, "counter_init", default={}) or {}),
        mutex=list(_get(obj, "mutex", "mutexes", default=[]) or []),
        home=_get(obj, "home"),
        terminal=list(_get(obj, "terminal", default=[]) or []),
        name=str(_get(obj, "name", default="net")),
    )


_PG = {1: "high", 2: "low", 3: "rise", 4: "fall"}
_PA = {1: "high", 2: "low", 3: "toggle", 4: "data", 5: "release", 6: "od_data"}
_CG = {1: "zero", 2: "nonzero"}
_DG = {1: "one", 2: "zero", 3: "tx_empty"}
_CA = {1: "reload", 2: "dec", 3: "inc"}
_DA = {1: "load", 2: "shift", 3: "push"}


def from_image(words, cfg, symbols=None, mutex=(), home=None, terminal=(), name="image"):
    """Decode a flat config image (netfmt.md sections 3-4) into a Net.

    `symbols` may give place / row / pin names ({"places": [...], "rows": [...],
    "pins": {name: idx}}). Rows with no IN place are treated as unused slots
    (netfmt Q5: a real row needs at least one IN place). The data guard uses
    the row's single channel field DA_CHAN (netfmt section 2)."""
    from petri.config import row_fields, image_layout
    from petri.asm import check_image
    check_image(words, cfg)
    symbols = symbols or {}
    f = row_fields(cfg)
    lay = image_layout(cfg)
    rw = cfg.row_words

    def labels(n, prefix, given):
        """One label per index, all different, so a name stands for its index
        in the Net. The author's names win; a made-up one steps aside."""
        out, taken = [], set(given.values())
        for i in range(n):
            s = given.get(i, f"{prefix}{i}")
            while i not in given and s in taken:
                s = f"({s})"
            taken.add(s)
            out.append(s)
        return out

    def by_index(key):
        return {v: k for k, v in (symbols.get(key) or {}).items() if isinstance(v, int)}
    pnames = labels(cfg.places, "p", {i: n for i, n in enumerate((symbols.get("places") or [])[:cfg.places]) if n})
    # an index past the end (possible in a raw image) gets a label too
    cn = labels(1 << cfg.counter_idx_bits, "C", by_index("counters")).__getitem__
    kn = labels(1 << cfg.chan_idx_bits, "D", by_index("channels")).__getitem__
    pin = labels(16, "pin", by_index("pins")).__getitem__
    rnames = list(symbols.get("rows") or [])

    def val(bits, key):
        o, w = f[key]
        return (bits >> o) & ((1 << w) - 1)

    def places_of(mask):
        return tuple(pnames[i] for i in range(cfg.places) if mask >> i & 1)

    rows = []
    for slot in range(cfg.rows):
        bits = 0
        for k, wv in enumerate(words[lay["ROWS"] + slot * rw: lay["ROWS"] + (slot + 1) * rw]):
            bits |= (wv & 0xFFFF) << (16 * k)
        inm = val(bits, "IN")
        if inm == 0:
            continue
        read, inh, never = [], [], False
        for t in (0, 1):
            if val(bits, f"T{t}_VALID"):
                idx = val(bits, f"T{t}_IDX")
                if idx >= cfg.places:      # model: out-of-range test never holds
                    never = True
                    continue
                (inh if val(bits, f"T{t}_POL") else read).append(pnames[idx])
        if never:
            continue
        chan = kn(val(bits, "DA_CHAN"))
        pg = tuple((pin(val(bits, f"PG{i}_PIN")), _PG[val(bits, f"PG{i}_MODE")])
                   for i in (0, 1) if val(bits, f"PG{i}_MODE"))
        pa = tuple((pin(val(bits, f"PA{i}_PIN")), _PA[val(bits, f"PA{i}_MODE")])
                   for i in (0, 1) if val(bits, f"PA{i}_MODE"))
        cg = val(bits, "CG_MODE")
        ca = val(bits, "CA_MODE")
        if ca == 3 and not cfg.ctr_inc:
            ca = 0                         # mode 3 is no action without INC
        dg = val(bits, "DG_MODE")
        da = val(bits, "DA_MODE")
        rows.append(Row(
            name=rnames[slot] if slot < len(rnames) and rnames[slot] else f"r{slot}",
            index=slot, inp=places_of(inm), out=places_of(val(bits, "OUT")),
            read=tuple(read), inhibit=tuple(inh), pin_guards=pg, pin_actions=pa,
            counter_guard=(cn(val(bits, "CG_CTR")), _CG[cg]) if cg else None,
            counter_action=(cn(val(bits, "CA_CTR")), _CA[ca]) if ca else None,
            data_guard=(chan, _DG[dg]) if dg else None,
            data_action=(chan, _DA[da]) if da else None,
            delay=val(bits, "DELAY") if slot < cfg.timed else 0))
    mark = 0
    for k in range(cfg.mark_words):
        mark |= (words[lay["MARK"] + k] & 0xFFFF) << (16 * k)
    counters = {cn(i): words[lay["RELOAD"] + i] for i in range(cfg.counters)}
    # mutex: list of groups; a group is a place-index bitmask (asm) or names
    mx = [[places_of(g) if isinstance(g, int) else g for g in groups] for groups in mutex]
    return Net(pnames, rows, initial=places_of(mark), counters=counters,
               mutex=mx, home=home, terminal=list(terminal), name=name)


def check_text(text, cfg=None, name="net", **kw):
    """Assemble .pn text with the assembler and check it."""
    from petri import asm  # type: ignore
    from petri.config import DEFAULT
    cfg = cfg or DEFAULT
    a = asm.assemble_full(text, cfg)
    home = kw.pop("home", None if a.home is None else a.place_names(a.home))
    terminal = kw.pop("terminal", [a.place_names(t) for t in a.terminals])
    net = from_image(a.words, cfg, symbols=a.symbols, mutex=a.mutexes, home=home,
                     terminal=terminal, name=name)
    rep = check(net, sizes=cfg, **kw)
    rep.notes = list(a.notes)
    return rep


# ---------------------------------------------------------------- compiled form

class NetError(ValueError):
    pass


@dataclass
class _CRow:
    name: str
    index: int
    inm: int
    outm: int
    readm: int
    inhm: int
    pg: tuple
    cg: Optional[tuple]      # (counter idx, want_zero bool)
    dg: Optional[tuple]
    pa_pins: tuple
    ca: Optional[tuple]      # (counter idx, action)
    da: Optional[tuple]


class _Compiled:
    def __init__(self, net: Net, sizes: Sizes):
        self.net = net
        self.sizes = sizes
        self.places = list(net.places)
        if len(set(self.places)) != len(self.places):
            raise NetError("duplicate place names")
        if len(self.places) > sizes.places:
            raise NetError(f"{len(self.places)} places > {sizes.places}")
        if len(net.rows) > sizes.rows:
            raise NetError(f"{len(net.rows)} rows > {sizes.rows}")
        self.pidx = {p: i for i, p in enumerate(self.places)}
        self.cnames = list(net.counters)
        if len(self.cnames) > sizes.counters:
            raise NetError(f"{len(self.cnames)} counters > {sizes.counters}")
        self.cidx = {c: i for i, c in enumerate(self.cnames)}
        self.reload = [net.counters[c] for c in self.cnames]
        self.cmax = (1 << sizes.counter_bits) - 1

        rows = []
        for order, r in enumerate(net.rows):
            idx = r.index if r.index is not None else order
            cg = None
            if r.counter_guard:
                c, mode = r.counter_guard
                if mode not in COUNTER_GUARDS:
                    raise NetError(f"{r.name}: counter guard {mode!r}")
                cg = (self._c(c, r), mode == "zero")
            ca = None
            if r.counter_action:
                c, act = r.counter_action
                if act not in COUNTER_ACTIONS:
                    raise NetError(f"{r.name}: counter action {act!r}")
                ca = (self._c(c, r), act)
            for _, m in r.pin_guards:
                if m not in PIN_GUARDS:
                    raise NetError(f"{r.name}: pin guard {m!r}")
            for _, a in r.pin_actions:
                if a not in PIN_ACTIONS:
                    raise NetError(f"{r.name}: pin action {a!r}")
            if r.data_guard and r.data_guard[1] not in DATA_GUARDS:
                raise NetError(f"{r.name}: data guard {r.data_guard[1]!r}")
            if r.data_action and r.data_action[1] not in DATA_ACTIONS:
                raise NetError(f"{r.name}: data action {r.data_action[1]!r}")
            rows.append(_CRow(
                name=r.name, index=idx,
                inm=self._mask(r.inp, r), outm=self._mask(r.out, r),
                readm=self._mask(r.read, r), inhm=self._mask(r.inhibit, r),
                pg=tuple((str(p), m) for p, m in r.pin_guards),
                cg=cg,
                dg=tuple(r.data_guard) if r.data_guard else None,
                pa_pins=tuple(str(p) for p, _ in r.pin_actions),
                ca=ca,
                da=tuple(r.data_action) if r.data_action else None,
            ))
        if len({r.index for r in rows}) != len(rows):
            raise NetError("duplicate row indices")
        rows.sort(key=lambda r: r.index)
        self.rows = rows
        self.m0 = self._mask(net.initial, None)
        self.c0 = tuple(
            None if self.reload[i] is None else int(net.counter_init.get(c, 0)) & self.cmax
            for i, c in enumerate(self.cnames))
        self.home = self.m0 if net.home is None else self._mask(net.home, None)
        self.terminal = {self._mask(t, None) for t in net.terminal}
        self.mutex = []
        for groups in net.mutex:
            groups = [list(g) if isinstance(g, (list, tuple, set, frozenset)) else [g]
                      for g in groups]
            if len(groups) == 1:  # at most one place of the group
                groups = [[p] for p in groups[0]]
            if len(groups) < 2 or not all(groups):
                raise NetError(f"mutex {groups}: an empty group can never be marked")
            self.mutex.append(([self._mask(g, None) for g in groups], groups))

    def _c(self, c, r):
        if c not in self.cidx:
            raise NetError(f"{r.name}: unknown counter {c!r}")
        return self.cidx[c]

    def _mask(self, names, r):
        m = 0
        for p in names:
            if p not in self.pidx:
                where = f"{r.name}: " if r else ""
                raise NetError(f"{where}unknown place {p!r}")
            m |= 1 << self.pidx[p]
        return m

    def fmt_marking(self, m):
        return "{" + " ".join(p for i, p in enumerate(self.places) if m >> i & 1) + "}"

    def fmt_state(self, s):
        m, c = s
        txt = self.fmt_marking(m)
        used = {r.cg[0] for r in self.rows if r.cg} | {r.ca[0] for r in self.rows if r.ca}
        tracked = [f"{n}={v}" for i, (n, v) in enumerate(zip(self.cnames, c))
                   if v is not None and i in used]
        return txt + (" " + " ".join(tracked) if tracked else "")


# ---------------------------------------------------------------- semantics

_PIN_COMPAT = {  # which pin-guard modes can hold on the same clock
    ("high", "high"), ("low", "low"), ("rise", "rise"), ("fall", "fall"),
    ("high", "rise"), ("rise", "high"), ("low", "fall"), ("fall", "low"),
}


def _guards_compatible(a: _CRow, b: _CRow) -> bool:
    for pa, ma in a.pg:
        for pb, mb in b.pg:
            if pa == pb and (ma, mb) not in _PIN_COMPAT:
                return False
    da, db = a.dg, b.dg
    if da and db and da[0] == db[0] and {da[1], db[1]} == {"one", "zero"}:
        return False  # one end bit per channel per clock
    # LOAD needs TX data; a "TX FIFO empty" guard on the same channel can't hold too
    for x, y in ((a, b), (b, a)):
        if x.dg and x.dg[1] == "tx_empty" and y.da and y.da == (x.dg[0], "load"):
            return False
    return True


def _self_consistent(r: _CRow) -> bool:
    if r.dg and r.dg[1] == "tx_empty" and r.da and r.da == (r.dg[0], "load"):
        return False
    for i, (p, m) in enumerate(r.pg):
        for q, n in r.pg[i + 1:]:
            if p == q and (m, n) not in _PIN_COMPAT:
                return False
    return True


class Checker:
    def __init__(self, net, sizes=None, max_states: int = 10**7,
                 dec_at_zero: str = "wrap", max_step_rows: Optional[int] = None):
        if sizes is None:
            sizes = Sizes.default()
        elif not isinstance(sizes, Sizes):  # a petri.config.Config
            sizes = Sizes.from_config(sizes)
        self.cn = _Compiled(from_model(net), sizes)
        self.max_states = max_states
        self.dec_at_zero = dec_at_zero
        self.max_step_rows = max_step_rows
        self.capped = False         # max_step_rows left a step out
        self.rows = [r for r in self.cn.rows if _self_consistent(r)]
        n = len(self.rows)
        self.compat = [[(self.rows[i].inm & self.rows[j].inm) == 0
                        and _guards_compatible(self.rows[i], self.rows[j])
                        for j in range(n)] for i in range(n)]

    # enabled rows (positions in self.rows) in state s
    def enabled(self, s):
        m, c = s
        out = []
        for k, r in enumerate(self.rows):
            if (m & r.inm) != r.inm or (m & r.readm) != r.readm or (m & r.inhm):
                continue
            if r.cg is not None:
                v = c[r.cg[0]]
                if v is not None and (v == 0) != r.cg[1]:
                    continue
            out.append(k)
        return out

    def steps(self, en):
        """All non-empty sets of enabled rows that can fire together."""
        res = []
        cap = self.max_step_rows

        def rec(start, chosen):
            for i in range(start, len(en)):
                k = en[i]
                if all(self.compat[k][j] for j in chosen):
                    chosen.append(k)
                    res.append(tuple(chosen))
                    if cap is None or len(chosen) < cap:
                        rec(i + 1, chosen)
                    elif not self.capped:
                        self.capped = any(all(self.compat[e][j] for j in chosen) for e in en[i + 1:])
                    chosen.pop()
        rec(0, [])
        return res

    def fire(self, s, step):
        """Return (list of successor states, events) for one step."""
        m, c = s
        cons = prod = 0
        events = []
        double = 0
        for k in step:
            r = self.rows[k]
            cons |= r.inm
            double |= prod & r.outm
            prod |= r.outm
        kept = m & ~cons
        over = (kept & prod) | double
        if over:
            events.append(("overflow", over))
        pins = {}
        for k in step:
            for p in self.rows[k].pa_pins:
                pins.setdefault(p, []).append(k)
        for p, ks in pins.items():
            if len(ks) > 1:
                events.append(("pinclash", (p, tuple(ks))))
        m2 = kept | prod
        acts = {}
        for k in step:
            if self.rows[k].ca:
                acts.setdefault(self.rows[k].ca[0], []).append((k, self.rows[k].ca[1]))
        cvals = [list(c)]
        for ci, al in acts.items():
            if len(al) > 1:
                events.append(("ctrclash", (self.cn.cnames[ci], tuple(k for k, _ in al))))
            outs = {self._ctr(c[ci], ci, a) for _, a in al}  # one action wins
            new = []
            for cv in cvals:
                for o in outs:
                    x = list(cv)
                    x[ci] = o
                    new.append(x)
            cvals = new
        chans = {}
        for k in step:
            if self.rows[k].da:
                chans.setdefault(self.rows[k].da[0], []).append(k)
        for ch, ks in chans.items():
            if len(ks) > 1:
                events.append(("chanclash", (ch, tuple(ks))))
        succ = list(dict.fromkeys((m2, tuple(cv)) for cv in cvals))
        return succ, events

    def _ctr(self, v, ci, act):
        if v is None:
            return None
        if act == "inc":
            return (v + 1) & self.cn.cmax
        if act == "reload":
            return int(self.cn.reload[ci]) & self.cn.cmax
        if v == 0:
            return self.cn.cmax if self.dec_at_zero == "wrap" else 0
        return v - 1

    def _is_wait(self, en):
        """Every enabled row depends on a free input (pin, data, FIFO)."""
        return all(self.rows[k].pg or self.rows[k].dg or
                   (self.rows[k].da and self.rows[k].da[1] == "load") for k in en)

    # ------------------------------------------------------------ search

    def run(self) -> "Report":
        cn = self.cn
        s0 = (cn.m0, cn.c0)
        index = {s0: 0}
        states = [s0]
        parent = [(-1, None)]
        succs = []           # forward edges, filled per expanded state
        first = {}           # property -> (state id, step, detail)
        dead = []
        waits = 0
        wait_example = None
        complete = True
        q = deque([0])

        def check_state(sid):
            m = states[sid][0]
            for mi, (masks, groups) in enumerate(cn.mutex):
                hit = [i for i, g in enumerate(masks) if m & g]
                if len(hit) > 1 and ("mutex", mi) not in first:
                    first[("mutex", mi)] = (sid, None, [groups[i] for i in hit])

        check_state(0)
        while q:
            sid = q.popleft()
            s = states[sid]
            en = self.enabled(s)
            edges = []
            if not en:
                dead.append(sid)
            elif self._is_wait(en):
                waits += 1
                if wait_example is None:
                    wait_example = sid
            for step in self.steps(en):
                nxt, events = self.fire(s, step)
                for kind, detail in events:
                    if kind not in first:
                        first[kind] = (sid, step, detail)
                for t in nxt:
                    tid = index.get(t)
                    if tid is None:
                        if len(states) >= self.max_states:
                            complete = False
                            continue
                        tid = len(states)
                        index[t] = tid
                        states.append(t)
                        parent.append((sid, step))
                        q.append(tid)
                        check_state(tid)
                    edges.append(tid)
            succs.append((sid, edges))
        self.states, self.parent = states, parent
        complete = complete and not self.capped
        return self._report(first, dead, waits, wait_example, complete, succs)

    def path(self, sid):
        seq = []
        while sid > 0:
            p, step = self.parent[sid]
            seq.append((step, sid))
            sid = p
        return list(reversed(seq))

    def _trace(self, sid, last_step=None):
        cn = self.cn
        lines = [f"  start {cn.fmt_state(self.states[0])}"]
        for step, t in self.path(sid):
            names = " | ".join(self.rows[k].name for k in step)
            lines.append(f"  fire [{names}] -> {cn.fmt_state(self.states[t])}")
        if last_step is not None:
            names = " | ".join(self.rows[k].name for k in last_step)
            lines.append(f"  fire [{names}] -> violation")
        return lines

    def _report(self, first, dead, waits, wait_example, complete, succs):
        cn = self.cn
        res = []

        def safety(key, title):
            if key in first:
                sid, step, detail = first[key]
                return Result(title, "FAIL", self._describe(key, detail),
                              self._trace(sid, step),
                              self._firing_seq(sid, step))
            return Result(title, "PASS" if complete else "INCOMPLETE",
                          "" if complete else "search bound hit before proof")

        res.append(safety("overflow", "1-safety (no OVERFLOW)"))
        res.append(safety("pinclash", "pin-driver exclusion (no PINCLASH)"))
        res.append(safety("ctrclash", "counter-action exclusion"))
        res.append(safety("chanclash", "channel-action exclusion"))
        for mi, (_, groups) in enumerate(cn.mutex):
            res.append(safety(("mutex", mi), "mutex " + " ".join(
                "{" + " ".join(g) + "}" for g in groups)))

        bad_dead = [d for d in dead if self.states[d][0] not in cn.terminal]
        if bad_dead:
            d = min(bad_dead)
            res.append(Result("deadlock freedom", "FAIL",
                              f"dead marking {cn.fmt_state(self.states[d])}: "
                              "no row can fire for any pin/data input",
                              self._trace(d), self._firing_seq(d, None)))
        else:
            res.append(Result("deadlock freedom", "PASS" if complete else "INCOMPLETE",
                              "" if complete else "state bound hit"))

        if not complete:
            res.append(Result("home-state reachability", "INCOMPLETE", "state bound hit"))
        else:
            n = len(self.states)
            rev = [[] for _ in range(n)]
            for sid, edges in succs:
                for t in edges:
                    rev[t].append(sid)
            good = [False] * n
            q = deque(i for i in range(n) if self.states[i][0] == cn.home)
            for i in q:
                good[i] = True
            while q:
                t = q.popleft()
                for p in rev[t]:
                    if not good[p]:
                        good[p] = True
                        q.append(p)
            bad = [i for i in range(n) if not good[i]]
            if bad:
                b = bad[0]
                res.append(Result("home-state reachability", "FAIL",
                                  f"home {cn.fmt_marking(cn.home)} unreachable from "
                                  f"{cn.fmt_state(self.states[b])}",
                                  self._trace(b), self._firing_seq(b, None)))
            else:
                res.append(Result("home-state reachability", "PASS",
                                  f"home {cn.fmt_marking(cn.home)} reachable from every state"))
        info = {"states": len(self.states), "complete": complete,
                "dead_markings": len(dead), "pin_waits": waits,
                "wait_example": cn.fmt_state(self.states[wait_example])
                if wait_example is not None else None}
        return Report(cn.net.name, res, info)

    def _firing_seq(self, sid, last_step):
        seq = [tuple(self.rows[k].name for k in step) for step, _ in self.path(sid)]
        if last_step is not None:
            seq.append(tuple(self.rows[k].name for k in last_step))
        return seq

    def _describe(self, key, detail):
        cn = self.cn
        if key == "overflow":
            return f"token arrives at marked place(s) {cn.fmt_marking(detail)}"
        if key == "pinclash":
            p, ks = detail
            return f"rows {', '.join(self.rows[k].name for k in ks)} act on pin {p} together"
        if key == "ctrclash":
            c, ks = detail
            return (f"rows {', '.join(self.rows[k].name for k in ks)} act on counter "
                    f"{c} together (undefined in spec v0.1)")
        if key == "chanclash":
            ch, ks = detail
            return (f"rows {', '.join(self.rows[k].name for k in ks)} act on channel "
                    f"{ch} together: only the lowest slot's action happens, with no fault")
        if isinstance(key, tuple) and key[0] == "mutex":
            return "marked together: " + " / ".join("{" + " ".join(g) + "}" for g in detail)
        return str(detail)


SOUNDNESS_NOTE = (
    "Soundness: explicit BFS over (marking, counters) with pins, data bits, FIFO "
    "contents and DELAY free and priority ignored; every chip run from reset "
    "(no host token writes while running) is a run here. Safety PASS (1-safety, "
    "PINCLASH, counter clash, channel clash, mutex) therefore holds on the chip. A FAIL may be a "
    "false alarm needing pin/data/timing behaviour that never occurs. Deadlock "
    "means no row can fire for any input; pin waits are counted, not failed. "
    "Home-state PASS is about the abstraction and assumes a cooperative outside "
    "world. Timing is not checked. INCOMPLETE = state bound hit, nothing proved.")


@dataclass
class Result:
    prop: str
    verdict: str            # PASS | FAIL | INCOMPLETE
    detail: str = ""
    trace: list = field(default_factory=list)
    firing_sequence: list = field(default_factory=list)


@dataclass
class Report:
    net: str
    results: list
    info: dict
    soundness: str = SOUNDNESS_NOTE
    notes: list = field(default_factory=list)       # from the assembler

    def verdict(self, prop_prefix):
        """The worst verdict among the properties that start with this text
        (a net can have several mutex lines)."""
        vs = [r.verdict for r in self.results if r.prop.startswith(prop_prefix)]
        for v in ("FAIL", "INCOMPLETE", "PASS"):
            if v in vs:
                return v
        raise KeyError(prop_prefix)

    @property
    def ok(self):
        return all(r.verdict == "PASS" for r in self.results)

    def text(self):
        out = [f"pncheck: {self.net}",
               f"states {self.info['states']}"
               f"{'' if self.info['complete'] else ' (BOUND HIT)'}, "
               f"dead markings {self.info['dead_markings']}, "
               f"pin waits {self.info['pin_waits']}"]
        if self.info.get("wait_example"):
            out.append(f"  e.g. waiting in {self.info['wait_example']}")
        out.extend(f"note: {n}" for n in self.notes)
        for r in self.results:
            out.append(f"{r.verdict:<10} {r.prop}" + (f": {r.detail}" if r.detail else ""))
            out.extend(r.trace)
        out.append(self.soundness)
        return "\n".join(out)


def check(net, **kw) -> Report:
    return Checker(net, **kw).run()


def main(argv=None):
    """Exit code 0: every line PASS. 1: some FAIL or INCOMPLETE. 2: not checked."""
    try:
        from petri.asm import AsmError
        from petri.config import DEFAULT, PRESETS
    except ImportError as e:
        print(f"pncheck: assembler not available ({e}); run it as "
              "python3 -m petri.pncheck from sw/", file=sys.stderr)
        return 2
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("net", help=".pn file")
    ap.add_argument("--preset", choices=sorted(PRESETS), default=DEFAULT.name,
                    help="chip sizes to assemble and check for (default: %(default)s, the shipped chip)")
    ap.add_argument("--max-states", type=int, default=10**7)
    ap.add_argument("--dec-at-zero", choices=("wrap", "saturate"), default="wrap",
                    help="the chip wraps; saturate is a what-if")
    a = ap.parse_args(argv)
    c = PRESETS[a.preset]
    try:
        with open(a.net, encoding="utf-8", newline="") as f:    # line ends as they are in the file
            text = f.read()
        rep = check_text(text, c, name=a.net, max_states=a.max_states, dec_at_zero=a.dec_at_zero)
    except (AsmError, NetError, OSError, UnicodeDecodeError) as e:
        print(f"pncheck: {a.net}: not checked: {e}", file=sys.stderr)
        return 2
    print(f"preset {c.name}: {c.places} places, {c.rows} rows ({c.timed} timed), "
          f"{c.counters} counters, {c.channels} channels")
    if a.dec_at_zero != "wrap":
        print("NOTE: --dec-at-zero saturate is not what the chip does")
    print(rep.text())
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
