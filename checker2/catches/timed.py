#!/usr/bin/env python3
"""Can the chip really reach the fault? A search like pncheck's that keeps the clock.

pncheck lets every row wait as long as it likes. The chip does not: an undelayed
row fires on the clock it is enabled, and the lower slot wins. This search
keeps both of those rules for every row, and keeps the exact wait of the rows
named in `exact`. What it still leaves open is always a choice for more behaviour:

    other delayed rows   may fire on any clock on which they are enabled
    input pins, bytes    any level or value on any clock
    FIFO fed by the host empty or not, on any clock
    counters in `free`   (the host writes them) zero or not, on any clock
    counters in `values` any of the listed values at each reload

unless `pins`, `regs` or `fifos` says that a pin the net drives itself, a shift
register or a FIFO that only the net fills is followed exactly. So if the search
ends without a fault, the chip has none, for every input and every host. If it
finds one, that is not a proof: more may have to be followed.

`follow()` ties the search to the reference model: along a model run, each next
state must be one of the search's successors (check.py does it for every net).
"""
import itertools
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "sw"))
from petri import PRESETS, asm, config as C                    # noqa: E402
from petri.model import Model, lean_apply, lean_code           # noqa: E402

CFG = PRESETS["feat-safe"]


class Search:
    def __init__(self, text, exact=(), free=(), pins=(), regs=(), fifos=(), values=None,
                 drop=(), jump=True):
        """exact: names of rows ("A -> B") whose wait is kept, or "all".
        drop: names of rows to leave out (to look at one mode of a net)."""
        self.a = asm.assemble_full(text, CFG)
        self.m = m = Model(CFG)
        m.load(self.a.words)
        self.names = self.a.symbols["rows"]
        assert set(drop) <= set(self.names), "unknown row name"
        self.rows = [(i, r) for i, r in enumerate(m.rows) if r.IN and self.names[i] not in drop]
        delayed = [i for i, r in self.rows if r.delay]
        self.exact = delayed if exact == "all" else [i for i in delayed if self.names[i] in exact]
        if exact != "all":
            assert set(exact) <= {self.names[i] for i in self.exact}, "unknown row name"
        self.pos = {i: k for k, i in enumerate(self.exact)}
        self.loose = {i for i in delayed if i not in self.pos}
        num = self.a.symbols
        self.free = {num["counters"][c] for c in free}
        self.pins = [num["pins"][p] for p in pins]
        self.regs = [num["channels"][c] for c in regs]
        self.fifos = [num["channels"][c] for c in fifos]
        self.values = {num["counters"][c]: tuple(v) for c, v in (values or {}).items()}
        self.jump = jump
        used = {x[0] for _, r in self.rows for x in (r.cg, r.ca) if x}
        self.ctrs = sorted(used - self.free)
        self.term = set(self.a.terminals)
        lv = [m.pin_out >> p & 1 if m.pin_oe >> p & 1 else 1 for p in self.pins]
        self.s0 = (m.marking, (0,) * len(self.exact), (0,) * len(self.ctrs),
                   tuple((m.pin_out >> p & 1, m.pin_oe >> p & 1, v, v, v) for p, v in zip(self.pins, lv)),
                   tuple((0,) * 8 for _ in self.regs), (0,) * len(self.fifos))

    # ------------------------------------------------------------ one clock
    def successors(self, s):
        """[(next state, slots fired, faults, clocks)], or a dead marking: []."""
        M, ages, ctrs, pins, regs, fifos = s
        ctr = dict(zip(self.ctrs, ctrs))
        level = {p: (x[3], x[4]) for p, x in zip(self.pins, pins)}      # s2, s3
        reg = dict(zip(self.regs, regs))
        fifo = dict(zip(self.fifos, fifos))
        chans = self.m.chans

        def end_bit(k):
            return reg[k][7 if chans[k].msb else 0] if k in reg else 2
        cand, atoms = [], {}
        for i, r in self.rows:
            if r.IN & ~M or any((M >> p & 1) == pol for p, pol in r.tests):
                continue
            need, ok = [], True
            for p, mode in r.pguards:
                now, was = level.get(p, (2, 2))
                want = [(("lv", p), now, 1 if mode in (C.PG_HIGH, C.PG_RISE) else 0)]
                if mode in (C.PG_RISE, C.PG_FALL):
                    want.append((("pv", p), was, 0 if mode == C.PG_RISE else 1))
                for atom, have, v in want:
                    if have == 2:
                        need.append((atom, v))
                    elif have != v:
                        ok = False
            if r.cg:
                c, mode = r.cg
                zero = 1 if mode == C.CG_ZERO else 0
                if c in ctr:
                    ok = ok and (ctr[c] == 0) == bool(zero)
                else:
                    need.append((("z", c), zero))
            if r.dg in (C.DG_BIT1, C.DG_BIT0):
                b, v = end_bit(r.chan), int(r.dg == C.DG_BIT1)
                if b == 2:
                    need.append((("d", r.chan), v))
                elif b != v:
                    ok = False
            for cond, v in ((r.dg == C.DG_TXEMPTY, 1), (r.da == C.DA_LOAD, 0)):
                if cond and r.chan in fifo:
                    ok = ok and (fifo[r.chan] == 0) == bool(v)
                elif cond:
                    need.append((("e", r.chan), v))
            if not ok:
                continue
            for p, mode in r.pacts:             # a data bit that lands on a followed pin
                if p in level and mode in (C.PA_DATA, C.PA_OD_DATA) and end_bit(r.chan) == 2:
                    atoms[("d", r.chan)] = 1
            for atom, _ in need:
                atoms[atom] = 1
            cand.append((i, r, need))
        if not cand:
            return []
        keys = list(atoms)
        # nothing to choose and only exact waits run: go straight to the next firing
        if self.jump and not keys and all(i in self.pos for i, _, _ in cand):
            d = min(r.delay - ages[self.pos[i]] for i, r, _ in cand)
            still = all(len(set(x[2:5])) == 1 and x[2] == (x[0] if x[1] else 1) for x in pins)
            if d > 0 and still:
                new = [0] * len(ages)
                for i, r, _ in cand:
                    new[self.pos[i]] = ages[self.pos[i]] + d
                return [((M, tuple(new), ctrs, pins, regs, fifos), (), (), d)]
        # which value a listed counter gets, if a row that may fire now reloads it
        for _, r, _ in cand:
            if r.ca and r.ca[0] in self.values and r.ca[1] == C.CA_RELOAD and ("r", r.ca[0]) not in keys:
                keys.append(("r", r.ca[0]))
        out = {}
        for vals in itertools.product(*(self.values[k[1]] if k[0] == "r" else (0, 1) for k in keys)):
            v = dict(zip(keys, vals))
            en = [(i, r) for i, r, need in cand if all(v[a] == x for a, x in need)]
            new, ready, maybe = [0] * len(ages), [], []
            for i, r in en:
                if i in self.pos:
                    k = self.pos[i]
                    if ages[k] == r.delay:
                        ready.append(i)
                    else:
                        new[k] = ages[k] + 1
                elif i in self.loose:
                    maybe.append(i)
                else:
                    ready.append(i)
            for n in range(len(maybe) + 1):
                for extra in itertools.combinations(maybe, n):
                    x = self._fire(s, sorted(ready + list(extra)), tuple(new), v, ctr, reg, fifo)
                    out[x] = 1
        return [(*x, 1) for x in out]

    def _fire(self, s, ready, ages, v, ctr, reg, fifo):
        M, _, _, pins, _, _ = s
        m, chans = self.m, self.m.chans
        seen, fired = 0, []
        for i in ready:
            r = m.rows[i]
            if not r.IN & seen:
                fired.append(i)
            seen |= r.IN
        cons = prod = 0
        faults, pact, cact, dact = [], {}, {}, {}
        for i in fired:
            cons |= m.rows[i].IN

        def bit(k):
            b = reg[k][7 if chans[k].msb else 0] if k in reg else 2
            return v.get(("d", k), 0) if b == 2 else b
        for i in fired:
            r = m.rows[i]
            both = prod & r.OUT & ~(M & ~cons)
            if both:
                faults.append(("two producers", both))
            prod |= r.OUT
            for p, mode in r.pacts:
                if p in pact:
                    faults.append(("PINCLASH", p))
                pact[p] = pact.get(p, 0) | lean_code(mode, bit(r.chan))
            for kind, act, x in (("counter clash", cact, r.ca), ("channel clash", dact, r.da and (r.chan, r.da))):
                if x:
                    if x[0] in act:
                        faults.append((kind, x[0]))
                    act.setdefault(x[0], x[1])
        if prod & M & ~cons:
            faults.append(("OVERFLOW", prod & M & ~cons))
        nc = []
        for c in self.ctrs:
            a = cact.get(c)
            nc.append(v.get(("r", c), m.reloads[c]) if a == C.CA_RELOAD else (ctr[c] + 1) & 255 if a == C.CA_INC
                      else (ctr[c] - 1) & 255 if a == C.CA_DEC else ctr[c])
        # what a guard learnt about an unknown bit stays known
        nr = {}
        for k in self.regs:
            x = list(reg[k])
            e = 7 if chans[k].msb else 0
            if x[e] == 2 and ("d", k) in v:
                x[e] = v[("d", k)]
            a = dact.get(k)
            if a == C.DA_LOAD:
                x = [2] * 8
            elif a == C.DA_SHIFT:
                fill = 2
                for p, y in zip(self.pins, pins):
                    if p == chans[k].pin:
                        fill = y[3]
                x = [fill] + x[:7] if chans[k].msb else x[1:] + [fill]
            nr[k] = tuple(x)
        nf = dict(fifo)
        for k, a in dact.items():
            if a == C.DA_LOAD and k in nf:
                nf[k] -= 1
        for k, a in dact.items():
            if a == C.DA_PUSH and chans[k].bridge and k ^ 1 in nf:
                nf[k ^ 1] = min(nf[k ^ 1] + 1, CFG.fifo_depth)
        np = []
        for p, (o, oe, s1, s2, _) in zip(self.pins, pins):
            pad = o if oe else 1                    # pins 0-7 are pulled up
            o2, oe2 = lean_apply(pact.get(p, 0), p, o << p, oe << p)
            np.append((o2 >> p & 1, oe2 >> p & 1, pad, s1, s2))
        t = ((M & ~cons) | prod, ages, tuple(nc), tuple(np), tuple(nr[k] for k in self.regs),
             tuple(nf[k] for k in self.fifos))
        return t, tuple(fired), tuple(faults)

    # --------------------------------------------------------------- search
    def show(self, f):
        kind, x = f
        if kind in ("OVERFLOW", "two producers"):
            return f"{kind} at {{{' '.join(self.a.place_names(x))}}}"
        key = {"PINCLASH": "pins", "counter clash": "counters", "channel clash": "channels"}[kind]
        return f"{kind} on {next(n for n, i in self.a.symbols[key].items() if i == x)}"

    def run(self, max_states=3_000_000, seconds=1200):
        """(complete, states, {fault text: path of (clocks, rows fired, marking)})"""
        t0 = time.time()
        parent = {self.s0: None}
        todo, found, complete = [self.s0], {}, True
        while todo:
            nxt = []
            for s in todo:
                succ = self.successors(s)
                if not succ and s[0] not in self.term:
                    found.setdefault(f"dead marking {{{' '.join(self.a.place_names(s[0]))}}}", (s, None))
                for t, fired, faults, d in succ:
                    for f in faults:
                        found.setdefault(self.show(f), (s, fired))
                    if t not in parent:
                        parent[t] = (s, fired, d)
                        nxt.append(t)
                if len(parent) > max_states or time.time() - t0 > seconds:
                    complete, nxt = False, []
                    break
            todo = nxt
        return complete, len(parent), {k: self._path(parent, *v) for k, v in found.items()}

    def _path(self, parent, s, last):
        seq = [(s, last, 1)] if last is not None else []
        while parent[s] is not None:
            p, fired, d = parent[s]
            seq.append((p, fired, d))
            s = p
        clock, out = 0, []
        for p, fired, d in reversed(seq):
            if fired:
                out.append((clock, [self.names[i] for i in fired], self.a.place_names(p[0])))
            clock += d
        return out

    # ------------------------------------------------- check against the model
    def project(self, m):
        def lv(x, p):
            return x >> p & 1
        return (m.marking, tuple(m.ages[i] for i in self.exact), tuple(m.counters[c] for c in self.ctrs),
                tuple((lv(m.pin_out, p), lv(m.pin_oe, p), lv(m.s1, p), lv(m.s2, p), lv(m.s3, p)) for p in self.pins),
                None, tuple(len(m.chans[k].tx) for k in self.fifos))

    def follow(self, m, s):
        """The search's state after one clock of the running model m, given the
        state s before it, or None if the search does not allow that step."""
        want = self.project(m)
        ok = [t for t, _, _, _ in self.successors(s) if t[:4] + (None,) + t[5:] == want and all(
            b in (2, m.chans[k].sr >> j & 1) for k, x in zip(self.regs, t[4]) for j, b in enumerate(x))]
        # several differ only in what is known of a register: keep the least known
        return max(ok, key=lambda t: sum(b == 2 for x in t[4] for b in x)) if ok else None
