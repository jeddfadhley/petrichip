"""My own NEC checker, written from TASK.md: decodes pin 8 of a run_handin
trace and checks every limit TASK.md lists.

    python3 handin/ir_nec/check_nec.py MSGS.json TRACE.txt
"""
import json
import sys

CLK = 50e6
US = CLK / 1e6
CAR = 26.3 * US


def main():
    msgs = [it["msg"] for it in json.load(open(sys.argv[1]))]
    ch = []
    for line in open(sys.argv[2]):
        n, v = line.split()
        ch.append((int(n), int(v, 16) >> 8 & 1))
    # edges of pin 8
    rises, highs, level, errs = [], [], 0, []
    t_on = None
    for n, b in ch:
        if b == level:
            continue
        if b:
            rises.append(n)
            t_on = n
        else:
            highs.append(n - t_on)
        level = b
    if level:
        errs.append("LED left on at end")
    # carrier and marks
    marks = []
    cur = [rises[0]]
    for k, r in enumerate(rises[1:], 1):
        fall = rises[k - 1] + highs[k - 1]
        if r - fall > 80 * US:          # a low gap longer than 80 us ends a mark
            marks.append(cur)
            cur = [r]
        else:
            cur.append(r)
    marks.append(cur)
    hmax = max(highs)
    pers = [b - a for m in marks for a, b in zip(m, m[1:])]
    if any(not 1250 <= p <= 1382 for p in pers):
        errs.append(f"carrier period out of range {min(pers)}..{max(pers)}")
    if hmax > 1250:
        errs.append(f"LED on {hmax} clocks")
    P = sum(pers) / len(pers)
    seg = []  # (mark_start, mark_len, space_len)
    for i, m in enumerate(marks):
        end = m[-1] + P
        ml = end - m[0]
        sp = marks[i + 1][0] - end if i + 1 < len(marks) else None
        seg.append((m[0], ml, sp))

    def ok(v, nom_us, what):
        nom = nom_us * US
        tol = 0.05 * nom + CAR
        if abs(v - nom) > tol:
            errs.append(f"{what}: {v / US:.1f} us, nominal {nom_us}")
        return abs(v - nom) <= tol

    def near(v, nom_us):
        return abs(v - nom_us * US) <= 0.05 * nom_us * US + CAR

    i, k, starts, got = 0, 0, [], []
    worst = {}
    def note(name, v, nom):
        e = (v / US - nom) / nom * 100
        if abs(e) > abs(worst.get(name, 0)):
            worst[name] = e
    while i < len(seg):
        st, ml, sp = seg[i]
        ok(ml, 9000, f"leader mark #{i}"); note("leader", ml, 9000)
        if sp is not None and near(sp, 2250):
            # repeat code
            note("rep space", sp, 2250)
            ok(seg[i + 1][1], 562.5, "repeat final mark"); note("mark", seg[i + 1][1], 562.5)
            if not starts:
                errs.append("repeat with no frame")
            else:
                ok(st - starts[-1], 108000, f"repeat start-to-start #{i}"); note("cycle", st - starts[-1], 108000)
            got.append("R")
            starts.append(st)
            i += 2
            continue
        ok(sp, 4500, f"header space #{i}"); note("hdr space", sp, 4500)
        if starts and st - starts[-1] < 0.95 * 108000 * US:
            errs.append(f"frame #{i} too soon")
        bits = []
        for j in range(32):
            _, m, s = seg[i + 1 + j]
            ok(m, 562.5, f"bit mark {j}"); note("mark", m, 562.5)
            if near(s, 562.5):
                bits.append(0); note("space0", s, 562.5)
            elif near(s, 1687.5):
                bits.append(1); note("space1", s, 1687.5)
            else:
                errs.append(f"bit {j} space {s / US:.1f}")
        _, m, s = seg[i + 33]
        ok(m, 562.5, "final mark"); note("mark", m, 562.5)
        by = [sum(bits[8 * q + b] << b for b in range(8)) for q in range(4)]
        if by[1] != by[0] ^ 0xFF or by[3] != by[2] ^ 0xFF:
            errs.append(f"inverse bytes wrong {by}")
        got.append((by[0], by[2]))
        starts.append(st)
        i += 34
    want = []
    for m in msgs:
        want.append((m["address"], m["command"]))
        want += ["R"] * m["repeats"]
    if got != want:
        errs.append(f"decoded {got}\n expected {want}")
    print(f"{len(marks)} marks, carrier {min(pers)}..{max(pers)} clocks, LED on max {hmax}")
    print("worst errors %:", {k: round(v, 2) for k, v in worst.items()})
    print("decoded:", got)
    print("OK" if not errs else "ERRORS:\n " + "\n ".join(errs[:20]))


main()
