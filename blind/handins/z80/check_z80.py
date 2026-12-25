"""Own checker (not part of the hand-in's runtime): makes random messages,
runs kit/run_handin.py with a trace, decodes the trace as a Z80 bus by
TASK.md's rules and checks every timing limit there.

    python3 handin/z80/check_z80.py [N_MESSAGES] [SEED]
"""
import json
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.abspath(os.path.join(HERE, "..", ".."))
TMP = os.path.join(TOP, ".tmp")
NS = 20                                   # ns per chip clock
M1, MREQ, IORQ, RD, WR, CLK = 0, 1, 2, 3, 4, 5
SNAME = {M1: "/M1", MREQ: "/MREQ", IORQ: "/IORQ", RD: "/RD", WR: "/WR"}
DPINS = [7, 8, 9, 10, 11, 12, 13, 14]


def gen_msgs(n, rng):
    msgs = []
    for _ in range(n - 1):
        k = rng.randint(1, 6)
        m = [["M1", rng.randrange(256)]]
        if rng.random() < 0.3 and k > 1:
            m.append(["M1", rng.randrange(256)])
        while len(m) < k:
            m.append([rng.choice(["M1", "MR", "MW", "IR", "IW"]), rng.randrange(256)])
        msgs.append(m)
    msgs.append([["M1", 0]])
    return msgs


def run(msgs, tag):
    os.makedirs(TMP, exist_ok=True)
    mf = os.path.join(TMP, f"msgs_{tag}.json")
    tf = os.path.join(TMP, f"trace_{tag}.txt")
    json.dump([{"msg": m, "bits": 11 * len(m)} for m in msgs], open(mf, "w"))
    out = subprocess.run([sys.executable, os.path.join(TOP, "kit", "run_handin.py"), "z80", mf,
                          "--preset", "feat-safe", "--trace", tf],
                         capture_output=True, text=True, cwd=TOP)
    print(out.stdout[-600:], out.stderr[-2000:])
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split()))
          for l in open(tf)]
    return ch, out


def decode(changes, expect):
    errs = []
    end = changes[-1][0] + 1
    v = [0] * end
    ci = 0
    cur = changes[0][1]
    for t in range(end):
        while ci < len(changes) and changes[ci][0] == t:
            cur = changes[ci][1]
            ci += 1
        v[t] = cur
    bit = lambda t, p: v[t] >> p & 1
    for s in SNAME:
        if not bit(0, s):
            errs.append(f"{SNAME[s]} low at clock 0")
    # clock edges
    edges = []                        # (t, level after)
    for t in range(1, end):
        if bit(t, CLK) != bit(t - 1, CLK):
            edges.append((t, bit(t, CLK)))
    for i in range(2, len(edges)):
        if (edges[i][0] - edges[i - 2][0]) * NS < 250:
            errs.append(f"CLK period {edges[i][0]-edges[i-2][0]} clocks at {edges[i][0]}")
    for i in range(1, len(edges)):
        if (edges[i][0] - edges[i - 1][0]) * NS < 110:
            errs.append(f"CLK half {edges[i][0]-edges[i-1][0]} clocks at {edges[i][0]}")
    etimes = [e[0] for e in edges]
    # strobe events, attached to the latest clock edge at or before them
    import bisect
    ev = []
    for t in range(1, end):
        for s in SNAME:
            if bit(t, s) != bit(t - 1, s):
                j = bisect.bisect_right(etimes, t) - 1
                ev.append((j, s, bit(t, s), (t - etimes[j]) * NS, t))
    dchg = [t for t in range(1, end) if any(bit(t, p) != bit(t - 1, p) for p in DPINS)]

    def dbyte(t):
        return sum(bit(t, p) << i for i, p in enumerate(DPINS))

    def stable(a, b):                 # no data change at samples in [a, b]
        return not any(a <= t <= b for t in dchg)

    LIM = {  # (kind): list of (edge offset, strobe, level, max ns)
        "M1": [(0, M1, 0, 100), (1, MREQ, 0, 85), (1, RD, 0, 95), (4, MREQ, 1, 85),
               (4, RD, 1, 85), (4, M1, 1, 100), (5, MREQ, 0, 85), (7, MREQ, 1, 85)],
        "MR": [(1, MREQ, 0, 85), (1, RD, 0, 95), (5, MREQ, 1, 85), (5, RD, 1, 85)],
        "MW": [(1, MREQ, 0, 85), (3, WR, 0, 80), (5, MREQ, 1, 85), (5, WR, 1, 80)],
        "IR": [(2, IORQ, 0, 75), (2, RD, 0, 85), (7, IORQ, 1, 85), (7, RD, 1, 85)],
        "IW": [(2, IORQ, 0, 75), (2, WR, 0, 80), (7, IORQ, 1, 85), (7, WR, 1, 80)],
    }
    got = []
    i = 0
    while i < len(ev):
        j, s, lv, d, t = ev[i]
        if lv != 0:
            errs.append(f"unexpected {SNAME[s]} rise at {t}")
            i += 1
            continue
        if s == M1:
            kind, j0 = "M1", j
        elif s == MREQ:
            same = [e for e in ev[i:i + 3] if e[0] == j and e[1] == RD and e[2] == 0]
            kind, j0 = ("MR" if same else "MW"), j - 1
        elif s == IORQ or (s in (RD, WR) and any(e[1] == IORQ and e[0] == j for e in ev[i:i + 3])):
            others = [e for e in ev[i:i + 3] if e[0] == j]
            kind = "IR" if any(e[1] == RD for e in others) else "IW"
            j0 = j - 2
        elif s == RD and any(e[1] == MREQ and e[0] == j for e in ev[i:i + 3]):
            kind, j0 = "MR", j - 1
        else:
            errs.append(f"unexpected {SNAME[s]} fall at {t}")
            i += 1
            continue
        tpl = LIM[kind]
        mine = ev[i:i + len(tpl)]
        if j0 < 0 or edges[j0][1] != 1:
            errs.append(f"{kind} at {t}: T1 is not a rising edge")
        want = sorted((j0 + o, st, l) for o, st, l, _ in tpl)
        have = sorted((e[0], e[1], e[2]) for e in mine)
        if want != have:
            errs.append(f"{kind} at {t}: strobes {have} want {want}")
            i += 1
            continue
        for (o, st, l, mx) in tpl:
            e = [x for x in mine if x[0] == j0 + o and x[1] == st and x[2] == l][0]
            if e[3] > mx:
                errs.append(f"{kind} at {t}: {SNAME[st]} {'rise' if l else 'fall'} {e[3]} ns > {mx}")
        tt = {(x[1], x[2], x[0] - j0): x[4] for x in mine}
        E = lambda o: etimes[j0 + o]
        nxt = etimes[j0 + (8 if kind in ("M1", "IR", "IW") else 6)] if j0 + 8 < len(etimes) else end
        if kind == "M1":
            if tt[(M1, 1, 4)] < max(tt[(MREQ, 1, 4)], tt[(RD, 1, 4)]):
                errs.append(f"M1 at {t}: /M1 rises before /MREQ,/RD")
            a = E(4) - 35 // NS - 1
            if not stable(a, tt[(RD, 1, 4)]):
                errs.append(f"M1 at {t}: data not stable")
            byte = dbyte(E(4))
        elif kind in ("MR", "IR"):
            o = 5 if kind == "MR" else 7
            a = E(o) - 50 // NS - 1
            if not stable(a, tt[(RD, 1, o)]):
                errs.append(f"{kind} at {t}: data not stable")
            byte = dbyte(E(o))
        else:
            a = E(1) + (150 + NS - 1) // NS
            if not stable(a, nxt - 1):
                errs.append(f"{kind} at {t}: write data not stable")
            byte = dbyte(nxt - 1)
            o = 3 if kind == "MW" else 2
            o2 = 5 if kind == "MW" else 7
            if (tt[(WR, 1, o2)] - tt[(WR, 0, o)]) * NS < 220:
                errs.append(f"{kind} at {t}: /WR pulse short")
        got.append([kind, byte])
        i += len(tpl)
    # /MREQ pulse widths
    mt = [(e[4], e[2]) for e in ev if e[1] == MREQ]
    for a, b in zip(mt, mt[1:]):
        w = (b[0] - a[0]) * NS
        if a[1] == 0 and w < 220:
            errs.append(f"/MREQ low pulse {w} ns at {a[0]}")
        if a[1] == 1 and w < 110:
            errs.append(f"/MREQ high {w} ns at {a[0]}")
    flat = [list(c) for m in expect for c in m]
    if got != flat:
        k = next((i for i, (a, b) in enumerate(zip(got, flat)) if a != b), min(len(got), len(flat)))
        errs.append(f"decoded {len(got)} cycles, want {len(flat)}; first diff at {k}: "
                    f"{got[k:k+2]} vs {flat[k:k+2]}")
    return got, errs, edges


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    msgs = gen_msgs(n, random.Random(seed))
    if n == 1:
        msgs = [[["M1", 0]]]
    ch, out = run(msgs, f"{n}_{seed}")
    got, errs, edges = decode(ch, msgs)
    print(f"{len(got)} cycles decoded, {len(errs)} errors")
    for e in errs[:30]:
        print("  ", e)
    sys.exit(1 if errs or out.returncode else 0)
