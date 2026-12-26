"""Turn a grown chain into the smallest net this file knows how to make, and .pn text
(demos/living-dish/README.md, step 5). Uses only ordinary places, rows, waits, one byte channel and counters.

While building, a net is a graph. A cell is a place. A link is a row:
  d      clocks from the token's arrival to the firing (the row says `after d-1`)
  act    None, 0, 1 or 'data': what the line does then
  bit    None, 0 or 1: only when the byte's end bit is this
  fifo   None, 'load' or 'empty'
  shift  the byte register moves on
  ctr    None, or (counter, guard, action): guard '==' '!=' None; action 'reload' 'dec' None
"""
from dataclasses import dataclass, replace

REST = 0
OPEN = 1 << 40        # stands for a wait not known yet


class CannotBuild(Exception):
    pass


@dataclass(frozen=True)
class Link:
    src: int
    dst: int
    d: int
    act: object = None
    bit: object = None
    fifo: object = None
    shift: bool = False
    ctr: tuple = ()

    def what(self):
        """Everything but the two ends."""
        return (self.d, self.act, self.bit, self.fifo, self.shift, self.ctr)


@dataclass
class Tip:
    """A place where the net is still growing: `p` clocks after `src` got its token, the next thing happens."""
    src: int
    p: int
    bit: object = None
    fifo: object = None
    shift: bool = False

    @property
    def plain(self):
        return self.bit is None and self.fifo is None and not self.shift


class Graph:
    def __init__(self):
        self.links = []
        self.n = 1
        self.reloads = {}
        self.frames = []

    def cell(self):
        self.n += 1
        return self.n - 1

    def cells(self):
        out = [REST]
        for ln in self.links:
            for c in (ln.src, ln.dst):
                if c not in out:
                    out.append(c)
        return out

    def outs(self, c):
        return [ln for ln in self.links if ln.src == c]

    def link(self, tip, dst, act, d=None):
        self.links.append(Link(tip.src, dst, tip.p if d is None else d, act, tip.bit, tip.fifo, tip.shift))

    def piece(self, tips, lv, n):
        """All tips go to one new cell, the line goes to lv, and the cell lasts n clocks."""
        c = self.cell()
        for t in tips:
            self.link(t, c, lv)
        return Tip(c, n)

    def become(self, old, new):
        self.links = [replace(ln, src=new if ln.src == old else ln.src, dst=new if ln.dst == old else ln.dst)
                      for ln in self.links]

    def join(self, tips):
        """One tip out of several, keeping every duration."""
        tips = list(tips)
        out = [tips[0]]
        for t in tips[1:]:                              # two open cells with the same wait are one cell
            for o in out:
                if t.plain and o.plain and t.p == o.p and t.src != o.src and not self.outs(t.src) and not self.outs(o.src):
                    self.become(t.src, o.src)
                    break
            else:
                out.append(t)
        if len(out) == 1 and out[0].plain:
            return out[0]
        low = min(out, key=lambda t: (t.p, not t.plain))
        if low.plain and not self.outs(low.src) and sum(t.p == low.p for t in out) == 1:
            for t in out:
                if t is not low:
                    self.link(t, low.src, None, t.p - low.p)
            return low
        m = low.p - 1
        if m < 1:
            raise CannotBuild("two things must happen on neighbouring clocks, and a row needs one clock.")
        c = self.cell()
        for t in out:
            self.link(t, c, None, t.p - m)
        return Tip(c, m)

    # ------------------------------------------------ folding
    def tidy(self):
        """Two rows that differ only in the bit and drive that bit are one DATA row; drop doubles."""
        out = []
        for ln in dict.fromkeys(self.links):
            twin = next((o for o in out if o.bit is not None and ln.bit == 1 - o.bit and o.src == ln.src and o.dst == ln.dst
                         and replace(o, bit=None, act=None) == replace(ln, bit=None, act=None)
                         and (o.act, o.bit) in ((0, 0), (1, 1)) and (ln.act, ln.bit) in ((0, 0), (1, 1))), None)
            if twin:
                out[out.index(twin)] = replace(twin, bit=None, act="data")
            else:
                out.append(ln)
        self.links = out

    def rest_as_pause(self):
        """If a cell's `next byte` row does what REST's own row does, it can simply go to REST a clock early."""
        wake = [ln for ln in self.links if ln.src == REST]
        if len(wake) != 1:
            return {}
        w = wake[0]
        for c in self.cells():
            o = self.outs(c)
            if c != REST and len(o) == 2:
                ld = next((x for x in o if x.fifo == "load"), None)
                em = next((x for x in o if x.fifo == "empty"), None)
                if ld and em and ld.d == em.d and ld.d >= 2 and em.dst == REST and em.act is None \
                        and replace(ld, src=REST, d=1) == w and not ld.ctr and not em.ctr:
                    self.links = [x for x in self.links if x not in (ld, em)] + [Link(c, REST, ld.d - 1, None)]
        return {}

    def same(self):
        """Cells that do the same things next are one cell."""
        moved = {}
        while True:
            seen = {}
            for c in self.cells():
                if c == REST or not self.outs(c):
                    continue
                k = frozenset((ln.what(), "self" if ln.dst == c else ln.dst) for ln in self.outs(c))
                if k in seen:
                    self.become(c, seen[k])
                    self.links = list(dict.fromkeys(self.links))
                    moved = {a: seen[k] if b == c else b for a, b in moved.items()}
                    moved[c] = seen[k]
                    break
                seen[k] = c
            else:
                return moved

    def loop(self):
        """Fold the repeating run of cells that saves most. Returns {old: new} or {}."""
        best = None
        cells = self.cells()
        for z0 in cells:
            if z0 == REST:
                continue
            for z1 in self._ahead(z0):
                f = self._fold(z0, z1)
                if f and (best is None or f[0] > best[0]):
                    best = f
        if not best or best[0] <= 0 or len(self.reloads) >= 4:
            return {}
        _, links, moved, n = best
        k = len(self.reloads)
        self.reloads[k] = n
        self.links = links
        return moved

    def _ahead(self, z):
        out, todo = [], [z]
        while todo:
            for ln in self.outs(todo.pop(0)):
                if ln.dst not in (REST, z) and ln.dst not in out:
                    out.append(ln.dst)
                    todo.append(ln.dst)
        return out

    def _fold(self, z0, z1):
        """z0 .. z1 is one turn. Follow later turns while they copy it; the first cell that differs is the way out."""
        body, todo = [z0], [z0]
        while todo:
            for ln in self.outs(todo.pop(0)):
                if ln.dst == REST or ln.dst == z0:
                    return None
                if ln.dst != z1 and ln.dst not in body:
                    body.append(ln.dst)
                    todo.append(ln.dst)
        if not any(ln.dst == z1 for b in body for ln in self.outs(b)):
            return None
        moved, turns, top, exit_ = {}, 1, z1, None
        while exit_ is None:
            m, todo, nxt = {z0: top}, [z0], None
            while todo:
                x = todo.pop(0)
                y = m[x]
                a, b = {ln.what(): ln.dst for ln in self.outs(x)}, {ln.what(): ln.dst for ln in self.outs(y)}
                ok = a.keys() == b.keys() and len(a) == len(self.outs(x)) and len(b) == len(self.outs(y))
                if ok:
                    for w, dx in a.items():
                        dy = b[w]
                        if dx == z1:
                            ok = nxt in (None, dy) and dy != REST and dy not in m.values() and dy not in moved and dy not in body
                            nxt = dy
                        elif dx in m:
                            ok = m[dx] == dy
                        else:
                            ok = dy != REST and dy not in m.values() and dy not in moved and dy not in body
                            m[dx] = dy
                            todo.append(dx)
                        if not ok:
                            break
                if not ok:
                    if todo or exit_ is not None:
                        return None             # the difference is inside a branch
                    exit_ = x
                    break
            moved.update({y: x for x, y in m.items()})
            if exit_ is None:
                turns += 1
                top = nxt
        gone = set(moved)
        y_exit = m[exit_]
        # nobody outside may enter a cell that goes away, or the body anywhere but z0
        inside = gone | set(body)
        for ln in self.links:
            if ln.src not in inside and ln.dst in inside and ln.dst != z0:
                return None
            if ln.src not in inside and ln.dst == z0 and ln.ctr:
                return None
        k = len(self.reloads)
        links = []
        for ln in self.links:
            if ln.src in gone and ln.src != y_exit:
                continue
            g = ln
            if ln.src == y_exit or ln.src == exit_:
                if ln.ctr:
                    return None
                g = replace(ln, src=exit_, ctr=(k, "!=", "dec") if ln.src != y_exit else
                            # the way out can lead straight back in (bytes with no pause between): start a new count
                            (k, "==", "reload" if ln.dst == z0 else None))
            elif ln.src not in inside and ln.dst == z0:
                g = replace(ln, ctr=(k, None, "reload"))
            if ln.src in inside and ln.src != y_exit and ln.dst == z1:
                g = replace(g, dst=z0)
            links.append(g)
        if turns < 2 or turns > 255:       # one turn twice is no loop, only a puzzle
            return None
        links = list(dict.fromkeys(links))
        if any(ln.dst in gone or ln.src in gone for ln in links):
            return None
        saved = len(gone) + len(self.links) - len(links)
        return saved, links, moved, turns

    def snapshot(self, title, moved=None):
        self.frames.append(dict(title=title, cells=self.cells(), links=list(self.links), moved=dict(moved or {})))


@dataclass
class Net:
    text: str
    places: int
    rows: int
    frames: list
    names: dict
    rest: int

    @property
    def size(self):
        return self.places + self.rows


def _splits(g, tip, chain, upto=None):
    """Grow the splits after `tip`. Returns the open tips and the level if it is certain."""
    lv = chain.opening[-1][0]
    tips = [tip]
    msb = len(chain.splits) > 1 and chain.splits[1][0] < chain.splits[0][0]
    at = 7 if msb else 0
    for bit, between, one, zero in chain.splits[:upto]:
        for q, n in between:
            tips = [g.piece(tips, q, n)]
            lv = q
        t = g.join(tips)
        for _ in range(abs(bit - at)):                  # throw away bits the line never shows
            c = g.cell()
            g.links.append(Link(t.src, c, 1, shift=True))
            t = Tip(c, t.p - 1)
            if t.p < 1:
                raise CannotBuild("there is no time to skip a data bit.")
        at = bit - 1 if msb else bit + 1
        tips = []
        # two opposite levels for the same time: say both, so all such splits look alike and can fold
        level = len(one) == len(zero) and one and one[0][1] == zero[0][1]
        for v, side in ((1, one), (0, zero)):
            x, l2 = Tip(t.src, t.p, bit=v, shift=True), lv
            for q, n in side:
                if q == l2 and not (level and x.bit is not None):
                    x = replace(x, p=x.p + n)
                else:
                    x = g.piece([x], q, n)
                    l2 = q
            tips.append((x, l2))
        lv = tips[0][1] if tips[0][1] == tips[1][1] else None
        tips = [x for x, _ in tips]
        # open cells with the same wait are one cell at once: the two sides have joined
        if all(x.plain for x in tips) and tips[0].p == tips[1].p:
            tips = [g.join(tips)]
    return tips, lv, msb


def _whole(chain, g):
    rest = chain.rest
    # opening of the first byte
    t = Tip(REST, 1, fifo="load")
    for lv, n in chain.opening:
        t = g.piece([t], lv, n)
    first = t
    top = g.cell()                                      # the last fixed cell before the first split, wait not known yet
    tips, lv, msb = _splits(g, Tip(top, OPEN), chain)
    # after the last split: another byte, or the end
    part, close = list(chain.parting), list(chain.closing)
    lg, le = (part[0][0] if part else None), (close[0][0] if close else rest)
    if part and lg == le:
        dg, de = part[0][1], close[0][1] if close else None
        m = dg if de is None else min(dg, de)
        t = g.piece(tips, lg, m)
        part[0] = (lg, dg - m)
        if close:
            close[0] = (le, de - m)
        lv = lg
    else:
        t = g.join(tips)
    part, close = list(joined_(part)), list(joined_(close))
    more, end = replace(t, fifo="load"), replace(t, fifo="empty")
    l2 = lv
    for q, n in part:
        if q == l2:
            more = replace(more, p=more.p + n)
        else:
            more, l2 = g.piece([more], q, n), q
    if more.fifo:                                       # no change of level to load on: load first
        if more.p < 2:
            raise CannotBuild("there is no clock left to load the next byte.")
        c = g.cell()
        g.link(more, c, None, 1)
        more = Tip(c, more.p - 1)
    l2 = lv
    for q, n in close:
        if q == l2:
            end = replace(end, p=end.p + n)
        else:
            end, l2 = g.piece([end], q, n), q
    g.link(end, REST, None if l2 == rest else rest)
    # the opening and the pause both lead to `top`
    enter = [first, more]
    m = min(x.p for x in enter)
    if first.p != more.p and any(g.outs(x.src) for x in enter if x.p == m):
        raise CannotBuild("the pause cannot be shared.")
    for x in enter:
        if x.p == m:
            g.become(x.src, top)
        else:
            g.link(x, top, None, x.p - m)
    fixed = []
    for ln in g.links:
        d = ln.d - OPEN + m if ln.d > OPEN // 2 else ln.d
        if d < 1:
            raise CannotBuild("the first data bit comes too soon after the byte is loaded.")
        fixed.append(replace(ln, d=d))
    g.links = fixed
    return msb


def joined_(ps):
    return [p for p in ps if p[1] > 0]


def build(chain):
    if not chain.opening or not chain.splits:
        raise CannotBuild("a message must open with a fixed change of level.")
    # the growth as it happened: opening, then one split after another
    grow_frames = []
    for i in range(1, len(chain.splits) + 1):
        g = Graph()
        t = Tip(REST, 1, fifo="load")
        for lv, n in chain.opening:
            t = g.piece([t], lv, n)
        if i == 1:
            g.snapshot("opening")
            grow_frames += g.frames
            g.frames = []
        try:
            _splits(g, t, chain, i)
        except CannotBuild:
            break
        g.tidy()
        g.snapshot(f"split {i}")
        grow_frames += g.frames
    g = Graph()
    msb = _whole(chain, g)
    g.tidy()
    g.snapshot("whole byte")
    before = set(g.cells())
    moved = g.same()
    g.tidy()
    g.snapshot("same", moved)
    g.rest_as_pause()
    moved = g.same()
    g.snapshot("rest", moved)
    while True:
        moved = g.loop()
        if not moved:
            break
        more = g.same()
        g.tidy()
        moved = {a: more.get(b, b) for a, b in moved.items()} | more
        g.snapshot("loop", moved)
    assert before
    text, names, nrows = to_pn(g, chain, msb)
    return Net(text, len(g.cells()), nrows, grow_frames + g.frames, names, chain.rest)


def to_pn(g, chain, msb):
    cells = [REST]                                      # in the order a token meets them
    for c in cells:
        cells += [ln.dst for ln in g.links if ln.src == c and ln.dst not in cells and not cells.append(ln.dst)] and []
    names = {c: "REST" if c == REST else f"C{i}" for i, c in enumerate(cells)}
    out = ["# Grown from recordings by sw/grower. Nobody wrote this net.", "net grown",
           "place REST* " + " ".join(names[c] for c in cells[1:]),
           f"pin OUT = 8 {'high' if chain.rest else 'low'}",
           f"chan BYTE = 0 in OUT {'msb' if msb else 'lsb'}"]
    for k, n in g.reloads.items():
        out.append(f"counter n{k} = {k} reload {n}")
    out.append("")
    rows = 0
    for c in cells:
        for ln in g.outs(c):
            when, do = [], []
            for x in ln.ctr and [ln.ctr]:
                k, guard, act = x
                if guard:
                    when.append(f"n{k} {guard} 0")
                if act:
                    do.append(f"{act} n{k}")
            if ln.bit is not None:
                when.append(f"BYTE bit{ln.bit}")
            if ln.fifo == "empty":
                when.append("BYTE empty")
            if ln.act is not None:
                do.insert(0, "OUT data BYTE" if ln.act == "data" else f"OUT {'high' if ln.act else 'low'}")
            if ln.fifo == "load":
                do.append("load BYTE")
            if ln.shift:
                do.append("shift BYTE")
            if ln.d > 65536:
                raise CannotBuild(f"a wait of {ln.d} clocks is longer than one row can wait.")
            out.append(f"{names[ln.src]} -> {names[ln.dst]}" + (f"  when {', '.join(when)}" if when else "")
                       + (f"  after {ln.d - 1}" if ln.d > 1 else "") + (f"  do {', '.join(do)}" if do else ""))
            rows += 1
    return "\n".join(out) + "\n", names, rows
