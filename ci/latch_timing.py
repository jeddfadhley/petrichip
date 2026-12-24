#!/usr/bin/env python3
"""Timing of the config latches, from the finished layout's delays (SDF).

The layout tool's own timing run skips these: the latch gates carry no clock
there ("unclocked register/latch pins"). This checks the write scheme of
hw/src/regs.ml on every latch, with post-route wire and cell delays:

  edge 0  data, target row and target word change
  edge 1  the pulse flop goes high   (one spare clock for data and decode)
  edge 2  the pulse flop goes low    (the latch closes)
  the next change of data or decode is at least NEXT clocks after edge 0

  python3 ci/latch_timing.py FILE.sdf [--period 20] [--lead 1]

Pessimistic: slowest path against fastest path, rise and fall mixed, no
credit for shared clock tree. Exit 1 on any failure. --lead 0 is a control
(no spare clock): it must fail.
"""
import argparse
import re
import sys
from collections import defaultdict

NEXT = 16            # clocks; the proof p_wr_space (notes/FORMAL.md) gives at least 32


def rng(txt):
    v = [float(x) for g in re.findall(r"\(([-\d.:]+)\)", txt) for x in g.split(":") if x]
    return (min(v), max(v)) if v else None


def unate(cell, pin):
    """+1: the output follows this input, -1: opposite, 0: could be either."""
    if re.search(r"_(nand|nor)\d?b", cell) or re.search(r"_(and|or)\d?b", cell):
        flip = pin.endswith("_N") or pin.endswith("N")
        s = -1 if re.search(r"_(nand|nor)", cell) else 1
        return -s if flip else s
    if re.search(r"_a\d+oi_|_o\d+ai_|_inv_|_nand\d_|_nor\d_", cell):
        return -1
    if re.search(r"_a\d+o_|_o\d+a_|_buf_|_and\d_|_or\d_|_dlygate", cell):
        return 1
    return 0


def read(path):
    fan, kind, checks = defaultdict(list), {}, defaultdict(dict)
    cell = inst = None
    for ln in open(path):
        s = ln.strip().replace("\\", "")
        if s.startswith("(INTERCONNECT"):
            _, a, b, rest = s.split(" ", 3)
            lo, hi = rng(rest)
            fan[b].append((a, lo, hi, 1))
        elif s.startswith("(CELLTYPE"):
            cell = s.split('"')[1]
        elif s.startswith("(INSTANCE"):
            inst = s[9:].strip(" )")
            kind[inst] = cell
        elif "(IOPATH" in s:
            m = re.search(r"\(IOPATH (\([a-z]+ \S+\)|\S+) (\S+) (.*)", s)
            a = m[1].strip("()").split()[-1]
            r = rng(m[3])
            if r:
                fan[f"{inst}.{m[2]}"].append((f"{inst}.{a}", *r, unate(cell, a)))
        elif s.startswith("(SETUP") or s.startswith("(HOLD") or s.startswith("(WIDTH") or s.startswith("(SETUPHOLD"):
            k = s[1:].split()[0]
            r = rng(s)
            if r:
                old = checks[inst].get(k, -9.0)
                checks[inst][k] = max(old, r[1])
    return fan, kind, checks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sdf")
    ap.add_argument("--period", type=float, default=20.0)
    ap.add_argument("--lead", type=int, default=1, help="spare clocks before the pulse (the design has 1)")
    ap.add_argument("--latches", type=int, help="the number of latches there must be")
    a = ap.parse_args()
    sys.setrecursionlimit(100000)
    fan, kind, checks = read(a.sdf)
    flop = {i for i, c in kind.items() if re.search(r"_s?dfr", c)}
    latch = sorted(i for i, c in kind.items() if re.search(r"_dl[hl]", c))
    if not latch:
        sys.exit("FAIL no latches in this layout")
    memo = {}

    def clk(pin):
        """(earliest, latest) clock arrival."""
        if pin == "clk":
            return 0.0, 0.0
        if pin not in memo:
            es = [(clk(s), lo, hi) for s, lo, hi, _ in fan[pin]]
            memo[pin] = (min(x[0] + lo for x, lo, _ in es), max(x[1] + hi for x, _, hi in es))
        return memo[pin]

    cone_memo = {}

    def cone(pin):
        """{flop: (earliest, latest, polarities)} of everything that can move this pin."""
        if pin in cone_memo:
            return cone_memo[pin]
        out = {}
        inst, _, p = pin.rpartition(".")
        if inst in flop and p != "D":
            c = clk(inst + ".CLK")
            es = [(lo, hi) for s, lo, hi, _ in fan[pin] if s.endswith(".CLK")]
            out = {inst: (c[0] + min(x for x, _ in es), c[1] + max(x for _, x in es), frozenset([1]))}
        elif not fan[pin]:
            out = {} if kind.get(inst, "").find("tie") >= 0 else {"PORT " + pin: (0, 0, frozenset([0]))}
        elif inst in latch_set and p == "Q":
            out = {"LATCH " + inst: (0, 0, frozenset([0]))}
        else:
            for s, lo, hi, u in fan[pin]:
                for f, (e, l, pol) in cone(s).items():
                    np = frozenset(u * x for x in pol)
                    if f in out:
                        o = out[f]
                        out[f] = (min(o[0], e + lo), max(o[1], l + hi), o[2] | np)
                    else:
                        out[f] = (e + lo, l + hi, np)
        cone_memo[pin] = out
        return out
    latch_set = set(latch)
    T, bad = a.period, []
    gs = {x: cone(x + ".GATE") for x in latch}
    ds = {x: cone(x + ".D") for x in latch}
    common = set.intersection(*(set(g) for g in gs.values()))
    decode = set().union(*(set(g) for g in gs.values())) - common
    data = set().union(*(set(d) for d in ds.values()))
    print(f"{a.sdf.split('/')[-1]}: {len(latch)} latches; flops behind the gates {len(common | decode)}, data flops {len(data)}")
    if a.latches and len(latch) != a.latches:
        bad.append(f"expected {a.latches} latches")
    # The scheme needs exactly one flop that can open a latch, and it must
    # reach every gate with one polarity (both would allow a glitch).
    pulses = [f for f in common if all(g[f][2] == frozenset([1]) for g in gs.values())]
    if len(common) != 1:
        # row and word bits are in every cone too: the pulse is the one with the same polarity everywhere
        print("  of these, rising with every gate (the pulse):", len(pulses))
    if len(pulses) != 1:
        bad.append(f"pulse flop not identified: {pulses}")
        print("FAIL", bad)
        sys.exit(1)
    pulse = pulses[0]
    if len(cone(pulse + ".D")) != 1:
        bad.append("the pulse flop is not fed by one flop (the arm flop) alone")
    if any(k.startswith(("PORT", "LATCH")) for k in common | decode | data):
        bad.append("a pin or a latch reaches a latch input")
    if (common | decode) & data or any(len(d) != 1 for d in ds.values()):
        bad.append("data and gate cones overlap, or a data input has more than one flop")
    m = dict(decode=[], width=[], setup=[], hold=[], decode_hold=[])
    for x in latch:
        g, d = gs[x], ds[x]
        pe, pl, _ = g[pulse]
        dec = [v for f, v in g.items() if f != pulse]
        dl, de = max(v[1] for v in d.values()), min(v[0] for v in d.values())
        c = checks[x]
        up_early, up_late = a.lead * T + pe, a.lead * T + pl
        dn_early, dn_late = (a.lead + 1) * T + pe, (a.lead + 1) * T + pl
        # decode settled at the gate before the pulse flop itself moves
        m["decode"].append((a.lead * T + clk(pulse + ".CLK")[0] - max((v[1] for v in dec), default=0), x))
        m["width"].append((dn_early - up_late - c["WIDTH"], x))
        m["setup"].append((dn_early - dl - c["SETUP"], x))
        m["hold"].append((NEXT * T + de - dn_late - max(c["HOLD"], 0), x))
        m["decode_hold"].append((NEXT * T + min((v[0] for v in dec), default=0) - dn_late, x))
    text = dict(decode="row and word decode settled before the pulse", width="pulse width over the cell's minimum",
                setup="data settled before the latch closes", hold="data held after the latch closes",
                decode_hold="decode held after the latch closes")
    for k, v in m.items():
        w = min(v)
        n = sum(s < 0 for s, _ in v)
        print(f"  {text[k]:46s} worst margin {w[0]:8.3f} ns  ({w[1]})  failing {n}")
        if n:
            bad.append(f"{k}: {n}")
    # stored bits must settle through the logic before anything can use them
    late = {}

    def settle(pin):
        if pin not in late:
            inst, _, p = pin.rpartition(".")
            if inst in latch_set:
                late[pin] = max(hi for s, _, hi, _ in fan[pin])
            elif inst in flop and p != "D":
                late[pin] = None
            else:
                v = [t + hi for t, hi in ((settle(s), hi) for s, _, hi, _ in fan[pin]) if t is not None]
                late[pin] = max(v) if v else None
        return late[pin]
    ends = [(settle(f + ".D"), f) for f in flop]
    w = max(e for e in ends if e[0] is not None)
    g = max(v[pulse][1] for v in gs.values())
    print(f"  {'stored bit to any flop, longest':46s} {w[0]:15.3f} ns  ({w[1]}); from the pulse: {g + w[0]:.1f} ns")
    if g + w[0] > NEXT * T:
        bad.append("stored bits settle too late")
    print("  pulse reaches every gate with one polarity: no glitch from it")
    print("FAIL " + "; ".join(bad) if bad else "PASS")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
