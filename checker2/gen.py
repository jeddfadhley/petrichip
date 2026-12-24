"""Random .pn texts from the grammar in the manual. Imports nothing from sw/petri.
Half are built from token loops that share resources (many of these are safe), half are arbitrary rows.
Names are picked to be awkward: C1 on counter 0, p3 on place 0, one name used for a place and a pin,
names shared by nets, names repeated in groups. About one text in five then gets a small slip."""
import random

ODD = ["C0", "C1", "C2", "C3", "C7", "D0", "D1", "D2", "p0", "p1", "p2", "p5", "pin0", "pin3", "pin8", "r0", "r1", "T0H", "Q2", "Q",
       "A", "B", "X", "Y", "N", "N.X", "M.A", "a", "_", "_x", "x.y", "IDLE", "BUS", "long_", "OUT", "x1F", "do_", "whenever", "e5"]

class Gen:
    def __init__(self, seed, repeats=True, forms=False):
        self.forms = forms                          # also write `after long` and `then`?
        self.repeats = repeats                      # may a group or a side of a row name a place twice?
        self.r = random.Random(seed)
        self.lines = []

    def sp(self, least=1):
        return self.r.choice(["", " "][least:] + [" ", " ", "  ", "\t", "   "]) if self.odd else " " * max(least, self.r.random() < .8)

    def fresh(self, taken, scope=""):
        for _ in range(200):
            n = self.r.choice(ODD) if self.r.random() < .6 else self.r.choice("ABCDEFGHPQRSTXYZ") + str(self.r.randrange(12))
            if scope + n not in taken:
                return n
        n = "Z" + str(len(taken)); return n

    def num(self, v):
        """v written in some way, without spaces unless allowed"""
        r = self.r; k = r.random()
        if k < .6 or v < 0: return str(v)
        if k < .7: return hex(v)
        if k < .8 and v > 1: return f"{v - 1}+1"
        if k < .87: return f"({v})"
        if k < .93: return f"{v * 2 + 1}/2"
        if self.consts:
            n, c = r.choice(self.consts)
            if c and v % c == 0 and v: return f"{v // c}{n}"
            return f"{n}+{v}-{n}"
        return f"--{v}"

    def make(self):
        r = self.r
        self.odd = r.random() < .5
        self.consts, self.places, self.ctrs = [], [], []          # (name as seen here, value)
        self.pins, self.chans = {}, {}
        glob = []
        for _ in range(r.randrange(3)):
            n = self.fresh([c for c, _ in self.consts]); v = r.choice([0, 1, 2, 3, 4, 10, 434])
            glob.append(f"const{self.sp()}{n}{self.sp(0)}={self.sp(0)}{self.num(v)}"); self.consts.append((n, v))
        for _ in range(r.randrange(1, 4)):
            n = self.fresh(self.pins); v = r.choice([0, 1, 3, 8, 9, 15])
            lv = r.choice(["", "", " high", " low", " z", " z1"]) if v not in self.pins.values() else ""
            glob.append(f"pin{self.sp()}{n} = {self.num(v)}{lv}"); self.pins[n] = v
        for _ in range(r.choice([0, 1, 1, 2])):
            n = self.fresh(self.chans); v = r.randrange(4)
            if v in self.chans.values(): continue
            opt = [f"in {r.choice(list(self.pins))}"] * (r.random() < .7) + [r.choice(["lsb", "msb"])] * (r.random() < .7) + ["bridge"] * (r.random() < .2)
            r.shuffle(opt)
            glob.append(" ".join([f"chan {n} = {self.num(v)}"] + opt)); self.chans[n] = v
        nets = r.choice([0, 0, 1, 2])
        blocks = [self.block("", r.random() < .5 or nets == 0)]
        names = []
        for _ in range(nets):
            n = self.fresh(names); names.append(n)
            blocks.append([f"net {n}"] + self.block(n + ".", True))
        out = glob + [l for b in blocks for l in b]
        if r.random() < .2: out.insert(r.randrange(len(out)), "")
        out = [l + (r.choice(["   # note", "# {A} -> B", " "]) if r.random() < .08 else "") for l in out]
        if self.odd: out = [(self.sp(0) if r.random() < .3 else "") + l for l in out]
        text = "\n".join(out) + r.choice(["", "\n", "\n\n"])
        return self.slip(text) if r.random() < .2 else text

    def block(self, scope, busy):
        r = self.r
        decl, rows, props = [], [], []
        mine = []
        full = {p for p, _ in self.places}
        for _ in range(r.randrange(2, 6) if busy else r.randrange(0, 2)):
            n = self.fresh(full, scope); full.add(scope + n); mine.append(n); self.places.append((scope + n, scope))
        loose = r.random() < .5
        # loops: a list of places with one token each
        loops, rest = [], list(mine)
        if not loose:
            while rest:
                k = min(len(rest), r.randrange(1, 4)); loops.append(rest[:k]); rest = rest[k:]
        star = {l[0] for l in loops} if not loose else {n for n in mine if r.random() < .4}
        if mine:
            decl.append("place" + "".join(self.sp() + n + "*" * (n in star) for n in mine))
        used = {v for _, v, _ in self.ctrs}
        for _ in range(r.choice([0, 0, 1, 1, 2]) if busy else 0):
            free = [i for i in range(8) if i not in used]
            n = self.fresh([scope + c for c, _, s in self.ctrs if s == scope])
            if any(s == scope and c == n for c, _, s in self.ctrs) or not free: continue
            v = r.choice(free) if r.random() < .7 else free[0]
            by_index = v != free[0] or r.random() < .5
            used.add(v); self.ctrs.append((n, v, scope))
            decl.append(f"counter{self.sp()}{n}" + (f" = {self.num(v)}" if by_index else "") + f" reload {self.num(r.choice([0, 1, 2, 3, 5]))}")
        P = mine + [p for p, s in self.places if s == ""] if mine else []
        C = [c for c, _, s in self.ctrs if s in ("", scope)]
        if loose:
            for _ in range(r.randrange(1, 6) if P else 0):
                rows.append(self.row(self.pick(P, r.choice([1, 1, 1, 2])), self.pick(P, r.choice([0, 1, 1, 1, 2])), P, C))
        else:
            glob = [p for p, s in self.places if s == "" and scope]
            for l in loops:
                for i, a in enumerate(l):
                    b = l[(i + 1) % len(l)]
                    extra = r.choice(glob) if glob and r.random() < .25 else None
                    ins, outs = [a], [b]
                    if extra in ins + outs and not self.repeats: extra = None
                    if extra: (ins if r.random() < .5 else outs).append(extra)
                    if extra and r.random() < .5: ins, outs = [a, extra], [b, extra]
                    rows.append(self.row(ins, outs, P, C))
                    if r.random() < .3: rows.append(self.row([a], [r.choice(l)], P, C))
        if len(mine) > 2 and r.random() < .12:              # two rows look at one empty place on the same clock
            a, b, c = r.sample(mine, 3)
            rows = [self.row([a], r.choice([[c], [c, a]]), P, [], f"not {c}"), self.row([b], [c], P, [], f"not {c}"), self.row([c], [], P, C)]
            decl[0] = "place" + "".join(self.sp() + n + "*" * (n in (a, b)) for n in mine)
        allp = [p for p, _ in self.places] if r.random() < .3 else P
        grp = lambda ps: "{" + self.sp(0) + self.sp().join(ps) + self.sp(0) + "}"
        if P and r.random() < .5:
            props.append("mutex " + self.sp().join(grp(self.pick(allp, r.choice([1, 1, 2, 2, 3]))) for _ in range(r.choice([2, 2, 2, 3]))))
        if P and r.random() < .15 and not self.lines: props.append("home " + grp(sorted(set(r.choices(P, k=r.randrange(3)))))); self.lines.append(1)
        if P and r.random() < .2: props.append("terminal " + " ".join(grp(r.sample(P, min(len(P), r.randrange(3))) if self.repeats else self.pick(P, r.randrange(3))) for _ in range(r.randrange(1, 3))))
        if r.random() < .3:                                 # an unusual order: rows and properties before what they name
            mix = decl + rows + props; tail = [m for m in mix if m not in decl]; r.shuffle(tail)
            cut = r.randrange(len(tail) + 1); return tail[:cut] + decl + tail[cut:]
        return decl + rows + props

    def row(self, ins, outs, P, C, must=None):
        r = self.r
        side = lambda s: self.sp().join(s) if s else "-"
        g, a, delay = [], [], 0
        free = r.choice([0, 0, 0, 1, 1, 2])                 # test arcs still allowed
        if must: g.append(must); free = min(free, 1)
        elif outs and r.random() < .3:                        # the usual guard against a full place
            g.append("not " + outs[0]); free = min(free, 1)
        for _ in range(free): g.append(r.choice(["", "not ", "not "]) + r.choice(P))
        if r.random() < .3:
            for _ in range(r.choice([1, 1, 2])): g.append(f"{r.choice(list(self.pins))} {r.choice(['high', 'low', 'rise', 'fall'])}")
        if C and r.random() < .5: g.append(f"{r.choice(C)} {r.choice(['==', '!='])} 0")
        ch = r.choice(list(self.chans)) if self.chans and r.random() < .5 else None
        if ch and r.random() < .4: g.append(f"{ch} {r.choice(['bit1', 'bit0', 'empty'])}")
        if r.random() < .3: a.append(f"{r.choice(list(self.pins))} {r.choice(['high', 'low', 'toggle', 'release'])}")
        if ch and r.random() < .3: a.append(f"{r.choice(list(self.pins))} {r.choice(['data', 'od'])} {ch}")
        if C and r.random() < .5: a.append(f"{r.choice(['reload', 'reload', 'dec', 'inc'])} {r.choice(C)}")
        if ch and r.random() < .5: a.append(f"{r.choice(['load', 'shift', 'push'])} {ch}")
        r.shuffle(g); r.shuffle(a)
        parts = []
        if g:
            t = g[0]
            for x in g[1:]: t += r.choice([", ", ",", " and ", " , "]) + x
            parts.append("when " + t)
        if r.random() < .3 and not any("rise" in x or "fall" in x for x in g): parts.append("after " + self.num(r.choice([0, 1, 3, 9, 433])))
        if self.forms and r.random() < .15 and (r.random() < .1 or not any(x in t for t in g for x in ("rise", "fall", "==", "!=", "bit", "empty"))):
            n = r.choice(["5", "65535", "65536", "65537", "65538", "70000", "131072", "131073", "200000", "0x30000", "2*65536+1", "(3)", "300000", "16777215", "16777216", "131070", "131071", "131072", "0"])
            parts = [p for p in parts if not p.startswith("after")] + [f"after{self.sp()}long{self.sp()}{n}"]
        if a:
            t = r.choice([", ", ",", " , "]).join(a)
            while self.forms and r.random() < .25:
                more = [f"{r.choice(list(self.pins))} {r.choice(['high', 'low', 'toggle', 'release'])}"]
                if C and r.random() < .4: more.append(f"{r.choice(['reload', 'dec', 'inc'])} {r.choice(C)}")
                if self.chans and r.random() < .3: more.append(f"{r.choice(['load', 'shift', 'push'])} {r.choice(list(self.chans))}")
                t += self.sp() + "then" + self.sp() + ", ".join(more)
            parts.append("do " + t)
        if r.random() < .15: r.shuffle(parts)
        at = f"@{r.randrange(40)} " if r.random() < .04 else ""
        return at + side(ins) + self.sp() + "->" + self.sp() + side(outs) + "".join(self.sp() + p for p in parts)

    def pick(self, ps, k):
        return self.r.choices(ps, k=k) if self.repeats else self.r.sample(sorted(set(ps)), min(k, len(set(ps))))

    def slip(self, text):
        """one small mistake, as a tired author would make"""
        import re
        r = self.r
        ls = text.split("\n"); i = r.choice([k for k, l in enumerate(ls) if l.strip()] or [0])
        w = re.split(r"(\s+|[{},*=()]|->)", ls[i]); w = [x for x in w if x]
        if not w: return text
        j = r.randrange(len(w)); k = r.randrange(9)
        if k == 0: del w[j]
        elif k == 1: w.insert(j, w[j])
        elif k == 2: w[j] = r.choice(ODD)
        elif k == 3: w.insert(j, r.choice(["*", ",", "{", "}", "{}", "0", "-", "->", "=", "and", "not", "do", "@3 ", ";", "%", "1.5"]))
        elif k == 4: w = [x for x in w if x.strip()] if r.random() < .5 else [x + " " for x in w]
        elif k == 5: ls.insert(i, ls[i])
        elif k == 6: ls.append(ls.pop(i))
        elif k == 7: w[j] = w[j].upper() if w[j].islower() else w[j].lower()
        else: w.append(r.choice([" junk", " A", "x", ",", " high", " {A}", "*"]))
        if k not in (5, 6): ls[i] = "".join(w)
        return "\n".join(ls)

def text(seed, repeats=True, forms=False): return Gen(seed, repeats, forms).make()
if __name__ == "__main__":
    import sys
    print(text(int(sys.argv[1])))
