"""Independent-ish checker of a run_handin.py trace against TASK.md (not used by handin.py).

    python3 handin/mcs48/check_trace.py TRACE.txt EXPECT.json

EXPECT.json: list of {"addr": a, "data": d} in order. One sample = 20 ns.
An edge is the first sample at the new level.
"""
import json
import sys

NS = 20


def load(path):
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split())) for l in open(path)]
    end = ch[-1][0] + 2000
    v = [0] * end
    for i, (n, val) in enumerate(ch):
        nxt = ch[i + 1][0] if i + 1 < len(ch) else end
        for k in range(n, nxt):
            v[k] = val
    return v


def main():
    v = load(sys.argv[1])
    exp = json.load(open(sys.argv[2]))
    ale = [x >> 8 & 1 for x in v]
    psen = [x >> 9 & 1 for x in v]
    hi = [x >> 10 & 0xF for x in v]
    bus = [x & 0xFF for x in v]
    n = len(v)
    rises = [k for k in range(1, n) if ale[k] and not ale[k - 1]]
    falls = [k for k in range(1, n) if not ale[k] and ale[k - 1]]
    pf = [k for k in range(1, n) if not psen[k] and psen[k - 1]]
    pr = [k for k in range(1, n) if psen[k] and not psen[k - 1]]
    errs = []
    # start-up: ALE high from clock 0 (pins start high), first fall without a /PSEN pulse
    print(f"ALE starts {ale[0]}, /PSEN starts {psen[0]}; {len(rises)} ALE rises, "
          f"{len(falls)} falls, {len(pf)} /PSEN falls, {len(pr)} rises")
    if psen[0] != 1:
        errs.append("/PSEN does not start high")
    got = []
    mins = {}

    def lim(name, val_ns, lo=None, hi_=None):
        mins.setdefault(name, [1e9, -1e9])
        mins[name][0] = min(mins[name][0], val_ns)
        mins[name][1] = max(mins[name][1], val_ns)
        if lo is not None and val_ns < lo:
            errs.append(f"{name} {val_ns} < {lo}")
        if hi_ is not None and val_ns > hi_:
            errs.append(f"{name} {val_ns} > {hi_}")

    for i, f in enumerate(pf):
        r = next(k for k in pr if k > f)
        # the ALE pulse before this /PSEN fall
        ar = max(k for k in rises if k < f)
        af = min(k for k in falls if k > ar)
        if af > f:
            errs.append(f"ALE high at /PSEN fall {f}")
        if any(ale[k] for k in range(af, r + 1)):
            errs.append(f"ALE rises before /PSEN rise in cycle {i}")
        lim("tLL", (af - ar) * NS, 150)
        lim("tLAFC2", (f - af) * NS, 60)
        lim("tCC2", (r - f) * NS, 350)
        # address: stable BUS and A8-A11 from af-tAL to af+tLA
        a_lo = bus[af - 1]
        a_hi = hi[af - 1]
        s = af
        while s > 0 and bus[s - 1] == a_lo:
            s -= 1
        lim("tAL(bus)", (af - s) * NS, 70)
        e = af
        while bus[e] == a_lo:
            e += 1
        lim("tLA", (e - af) * NS, 50)
        s = af
        while s > 0 and hi[s - 1] == a_hi:
            s -= 1
        lim("tAL(A8-11)", (af - s) * NS, 70)
        if any(hi[k] != a_hi for k in range(af, r + 1)):
            errs.append(f"A8-A11 change in cycle {i}")
        # does BUS stop carrying address before /PSEN falls?
        if bus[f - 1] == a_lo and a_lo != 0xFF:
            errs.append(f"cycle {i}: BUS still carries address at /PSEN fall")
        # data: unchanged from f + 210 ns through first sample with /PSEN high
        k0 = f + (210 + NS - 1) // NS
        d = bus[r]
        if any(bus[k] != d for k in range(k0, r + 1)):
            errs.append(f"cycle {i}: data not stable from tRD2 to /PSEN rise")
        # data valid time actually achieved
        s = r
        while bus[s - 1] == d:
            s -= 1
        lim("tRD2 actual", (s - f) * NS, None, 210)
        got.append({"addr": a_hi << 8 | a_lo, "data": d})
        nxt = [k for k in rises if k > ar]
        if nxt:
            lim("tCA2", (nxt[0] - r) * NS, 320)
            lim("tCY", (nxt[0] - ar) * NS, 1360)
    # every ALE pulse (also non-fetch) meets tLL
    for ar in rises:
        af = min(k for k in falls if k > ar)
        if (af - ar) * NS < 150:
            errs.append(f"short ALE at {ar}")
    if len(rises) != len(pf):
        print(f"note: {len(rises) - len(pf)} ALE rises without /PSEN pulse")
    for k, (g, x) in enumerate(zip(got, exp)):
        if g != x:
            errs.append(f"msg {k}: got {g} want {x}")
    if len(got) != len(exp):
        errs.append(f"{len(got)} fetches, {len(exp)} messages")
    for k, (lo, hi_) in mins.items():
        print(f"  {k:12s} min {lo:6.0f} ns  max {hi_:6.0f} ns")
    print("decoded", len(got), "fetches")
    print("OK" if not errs else "ERRORS:\n  " + "\n  ".join(errs[:30]))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
