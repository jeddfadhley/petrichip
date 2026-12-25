"""Independent STEP/DIR checker written from TASK.md (not used by handin.py).

    python3 handin/stepper_motor/check_trace.py MSGS.json TRACE.txt

Reads the run_handin trace (clock, 24-bit pin value), STEP = bit 8, DIR = bit 9.
Checks: STEP starts and ends low, t_WH >= 95, t_WL >= 95, rise-to-rise >= 200,
no DIR change within 33 clocks (650 ns at 20 ns, rounded up) before or after
a rising edge, no DIR change while STEP high, and the rising edges match the
moves one for one (count and DIR level of each).
"""
import json
import sys

WH, WL, PER, SU, HO = 95, 95, 200, 33, 33


def main(msgs_path, trace_path):
    msgs = [int(it["msg"]) for it in json.load(open(msgs_path))]
    ch = [(int(a), int(b, 16)) for a, b in (l.split() for l in open(trace_path) if l.strip())]
    step, dirv = [], []
    ps = pd = None
    for t, v in ch:
        s, d = v >> 8 & 1, v >> 9 & 1
        if s != ps:
            step.append((t, s))
            ps = s
        if d != pd:
            dirv.append((t, d))
            pd = d
    errs = []
    if step[0][1] != 0:
        errs.append("STEP not low at start")
    if step[-1][1] != 0:
        errs.append("STEP not low at end")
    rises = [t for t, s in step[1:] if s == 1]
    falls = [t for t, s in step[1:] if s == 0]
    dchg = [t for t, _ in dirv[1:]]

    def dir_at(t):
        lv = dirv[0][1]
        for tt, d in dirv:
            if tt <= t:
                lv = d
        return lv

    for i, r in enumerate(rises):
        f = next((x for x in falls if x > r), None)
        if f is None:
            errs.append(f"rise at {r} never falls")
            continue
        if f - r < WH:
            errs.append(f"high {f - r} at {r}")
        prevf = [x for x in falls if x < r]
        if prevf and r - prevf[-1] < WL:
            errs.append(f"low {r - prevf[-1]} before {r}")
        if i and r - rises[i - 1] < PER:
            errs.append(f"period {r - rises[i - 1]} at {r}")
        for c in dchg:
            if r - SU <= c <= r + HO:
                errs.append(f"DIR change at {c} near rise {r}")
    lv = step[0][1]
    hi_spans = list(zip(rises, falls[len(falls) - len(rises):]))
    for c in dchg:
        for r, f in hi_spans:
            if r <= c < f:
                errs.append(f"DIR change at {c} while STEP high")
    want = []
    for n in msgs:
        want += [1 if n > 0 else 0] * abs(n)
    got = [dir_at(r) for r in rises]
    if len(got) != len(want):
        errs.append(f"{len(got)} rising edges, want {len(want)}")
    else:
        bad = [i for i, (a, b) in enumerate(zip(got, want)) if a != b]
        if bad:
            errs.append(f"{len(bad)} edges with wrong DIR, first #{bad[0]}")
    pos = sum(1 if d else -1 for d in got)
    print(f"{len(rises)} steps, final position {pos} (want {sum(msgs)}), "
          f"min high {min((f - r for r, f in hi_spans), default=None)}, "
          f"min period {min((b - a for a, b in zip(rises, rises[1:])), default=None)}, "
          f"last clock {ch[-1][0]}")
    for e in errs[:20]:
        print("ERR", e)
    print("OK" if not errs else f"FAIL ({len(errs)} errors)")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
