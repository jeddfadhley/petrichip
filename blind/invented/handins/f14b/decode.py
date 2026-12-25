"""Strict SEESAW decoder, written from TASK.md only, for checking traces.

    python3 decode.py TRACE.txt START_CLOCK [END_CLOCK] [MSGS.json]

TRACE lines: "<clock> <hex value>" (kit/run_handin.py --trace). The capture
is from START_CLOCK (bench.cycles when setup() returned) to END_CLOCK.
Prints the decoded messages, the errors, and run-length statistics.
"""
import json
import sys


def runs_of(trace, start, end):
    pts = []
    with open(trace) as f:
        for line in f:
            c, v = line.split()
            pts.append((int(c), int(v, 16) & 3))
    out = []
    cur = None
    for i, (c, v) in enumerate(pts):
        nxt = pts[i + 1][0] if i + 1 < len(pts) else end
        a, b = max(c, start), min(nxt, end)
        if b <= a:
            continue
        if out and out[-1][0] == v:
            out[-1][1] += b - a
        else:
            out.append([v, b - a])
    return out


def sym(n):
    for s, (lo, hi) in enumerate(((35, 85), (110, 160), (185, 235), (260, 310))):
        if lo <= n <= hi:
            return s
    return None


def check(data):
    c = len(data)
    for b in data:
        c = (((c << 1) | (c >> 7)) & 255) ^ b
    return c


def decode(runs):
    errs, msgs, stats = [], [], {"pulse": set(), "gap": {}}
    if not runs:
        return msgs, errs, stats
    if runs[0][0] != 0:
        errs.append("first run not 0")
    if runs[-1][0] != 0 or runs[-1][1] < 1500:
        errs.append("last run not E")
    body = runs[1:]
    pulses, syms = [], []
    prev_pulse = False
    for i, (v, n) in enumerate(body):
        if v == 3:
            errs.append(f"run {i}: v=3")
        elif v in (1, 2):
            if not 25 <= n <= 55:
                errs.append(f"run {i}: pulse length {n}")
            if prev_pulse:
                errs.append(f"run {i}: pulse after pulse")
            stats["pulse"].add(n)
            pulses.append(v)
            prev_pulse = True
            continue
        else:
            if n >= 1500:
                # end of a message
                if pulses or syms:
                    for k, p in enumerate(pulses):
                        if p != (1 if k % 2 == 0 else 2):
                            errs.append(f"msg {len(msgs)}: pulse {k} on wrong wire")
                    if len(syms) % 4 or not 8 <= len(syms) <= 68:
                        errs.append(f"msg {len(msgs)}: {len(syms)} symbols")
                    else:
                        by = [(syms[j] << 6) | (syms[j + 1] << 4) | (syms[j + 2] << 2) | syms[j + 3]
                              for j in range(0, len(syms), 4)]
                        if check(by[:-1]) != by[-1]:
                            errs.append(f"msg {len(msgs)}: check {by[-1]:#x} != {check(by[:-1]):#x}")
                        msgs.append(by[:-1])
                pulses, syms = [], []
            else:
                s = sym(n)
                if s is None:
                    errs.append(f"run {i}: gap length {n}")
                else:
                    stats["gap"].setdefault(s, set()).add(n)
                    syms.append(s)
        prev_pulse = False
    if pulses or syms:
        errs.append("message cut off")
    return msgs, errs, stats


if __name__ == "__main__":
    trace, start = sys.argv[1], int(sys.argv[2])
    end = int(sys.argv[3]) if len(sys.argv) > 3 else 1 << 62
    msgs, errs, stats = decode(runs_of(trace, start, end))
    print("messages:", msgs)
    print("errors:", errs[:20])
    print("pulse lengths:", sorted(stats["pulse"]), "gap lengths:",
          {k: sorted(v) for k, v in sorted(stats["gap"].items())})
    if len(sys.argv) > 4:
        want = [it["msg"] for it in json.load(open(sys.argv[4]))]
        print("MATCH" if msgs == want and not errs else "MISMATCH")
