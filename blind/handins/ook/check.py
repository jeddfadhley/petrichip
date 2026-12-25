"""My own checker: random messages -> run_handin.py -> decode pin 8 from the trace.

    python3 handin/ook/check.py [count] [seed]

Written from TASK.md only. Not used by handin.py.
"""
import json
import math
import os
import random
import subprocess
import sys

TOP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
HC = 50e6 / 1024 / 2          # half cell in clocks
TOL = 0.1 * 2 * HC


def nibbles(m):
    i = m["id"]
    return ([i >> 12 & 15, i >> 8 & 15, i >> 4 & 15, i & 15, m["channel"],
             m["rolling"] >> 4, m["rolling"] & 15, m["flags"]] + list(m["data"]))


def expected_bits(m):
    nib = nibbles(m)
    cs = sum(nib) & 0xFF
    out = [1] * 24 + [0, 1, 0, 1]
    for v in nib + [cs & 15, cs >> 4]:
        out += [v >> k & 1 for k in range(4)]
    return out


def gen(rng, n=None):
    return {"id": rng.randrange(0x10000), "channel": rng.randrange(16),
            "rolling": rng.randrange(256), "flags": rng.randrange(16),
            "data": [rng.randrange(16) for _ in range(n or rng.randint(1, 12))]}


def decode(changes, msgs):
    # pin 8 edges
    edges, last = [], 0
    for t, v in changes:
        lv = v >> 8 & 1
        if lv != last:
            edges.append((t, lv))
            last = lv
    errs = []
    if edges and edges[0][1] != 1:
        errs.append("line not low at start")
    # split into messages: a gap of more than 3 ms low
    groups, cur = [], []
    for e in edges:
        if cur and e[1] == 1 and e[0] - cur[-1][0] > 150_000:
            groups.append(cur)
            cur = []
        cur.append(e)
    if cur:
        groups.append(cur)
    if len(groups) != len(msgs):
        errs.append(f"{len(groups)} bursts for {len(msgs)} messages")
    prev_end = None
    for k, (g, m) in enumerate(zip(groups, msgs)):
        exp = expected_bits(m)
        t0 = g[0][0]
        nh = 2 * len(exp)
        # fit half-cell from edges (index = nearest grid index with nominal HC)
        idx = [round((t - t0) / HC) for t, _ in g]
        n = len(g)
        mx, my = sum(idx) / n, sum(t for t, _ in g) / n
        sxx = sum((i - mx) ** 2 for i in idx)
        slope = sum((i - mx) * (t - my) for i, (t, _) in zip(idx, g)) / sxx
        icpt = my - slope * mx
        rate = 50e6 / (2 * slope)
        if abs(rate - 1024) > 10.24:
            errs.append(f"msg {k}: rate {rate:.3f}")
        worst = max(abs(t - (icpt + i * slope)) for i, (t, _) in zip(idx, g))
        if worst > TOL:
            errs.append(f"msg {k}: edge off grid by {worst:.0f} clocks")
        # sample levels mid half-cell
        levels = []
        j, lv = 0, 0
        for h in range(nh + 2):
            ts = icpt + (h + 0.5) * slope
            while j < n and g[j][0] <= ts:
                lv = g[j][1]
                j += 1
            levels.append(lv)
        bits = []
        for b in range(len(exp)):
            a, c = levels[2 * b], levels[2 * b + 1]
            if a == c:
                errs.append(f"msg {k}: bit {b} not Manchester ({a}{c})")
                break
            bits.append(a)
        if levels[nh] or levels[nh + 1]:
            errs.append(f"msg {k}: line high after last cell")
        if g[-1][1] != 0 or g[-1][0] > icpt + nh * slope + TOL:
            errs.append(f"msg {k}: trailing edge late or not low")
        if bits != exp:
            errs.append(f"msg {k}: bits differ, got {len(bits)} want {len(exp)}; first diff at "
                        f"{next((i for i, (x, y) in enumerate(zip(bits, exp)) if x != y), None)}")
        # max run length inside message
        runs = [g[i + 1][0] - g[i][0] for i in range(n - 1)]
        if runs and max(runs) > 2 * HC + TOL:
            errs.append(f"msg {k}: level lasts {max(runs)}")
        end = icpt + nh * slope
        if prev_end is not None:
            gap = t0 - prev_end
            if gap < 500_000:
                errs.append(f"msg {k}: gap {gap:.0f} clocks")
            print(f"  gap before msg {k}: {gap/50e3:.3f} ms")
        print(f"  msg {k}: n={len(m['data'])} rate {rate:.4f} Hz, worst edge {worst:.1f} clk, "
              f"bits {'OK' if bits == exp else 'BAD'}")
        prev_end = end
    return errs, groups


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rng = random.Random(seed)
    msgs = [gen(rng) for _ in range(count)]
    if seed == 1:
        msgs[0] = {"id": 0xF824, "channel": 1, "rolling": 0x5A, "flags": 8,
                   "data": [3, 2, 1, 0, 4, 5, 0]}
        if count > 2:
            msgs[1] = gen(rng, 12)
            msgs[1].update(id=0xFFFF, rolling=0xFF, channel=15, flags=15, data=[15] * 12)
            msgs[2] = gen(rng, 1)
            msgs[2].update(id=0, rolling=0, channel=0, flags=0, data=[0])
    items = [{"msg": m, "bits": 32 + 4 * len(m["data"])} for m in msgs]
    tmp = os.path.join(TOP, ".tmp")
    os.makedirs(tmp, exist_ok=True)
    mp, tp = os.path.join(tmp, f"msgs{seed}.json"), os.path.join(tmp, f"t{seed}.txt")
    json.dump(items, open(mp, "w"))
    r = subprocess.run([sys.executable, os.path.join(TOP, "kit", "run_handin.py"), "ook", mp,
                        "--preset", "feat-safe", "--trace", tp, "--max", "100000000"]
                       + sys.argv[3:], capture_output=True, text=True, cwd=TOP)
    print(r.stdout, r.stderr)
    changes = [(int(a), int(b, 16)) for a, b in (l.split() for l in open(tp))]
    errs, _ = decode(changes, msgs)
    print("ERRORS:" if errs else "ALL OK", *errs, sep="\n  ")
    return 1 if errs or r.returncode else 0


if __name__ == "__main__":
    sys.exit(main())
