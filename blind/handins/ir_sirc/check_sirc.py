"""Decode a run_handin.py trace of pin 8 as SIRC and check TASK.md's limits.
usage: python3 check_sirc.py MSGS.json TRACE.txt
Written from TASK.md only; not used by handin.py."""
import json
import sys

CLK = 50e6
msgs = [it["msg"] for it in json.load(open(sys.argv[1]))]
ch = [(int(a), int(b, 16) >> 8 & 1) for a, b in (l.split() for l in open(sys.argv[2]))]
end = ch[-1][0] + 1          # trace ends at the last change; tail is idle
runs = []                    # [level, start clock, length]
for i, (t, v) in enumerate(ch):
    nt = ch[i + 1][0] if i + 1 < len(ch) else end
    if runs and runs[-1][0] == v:
        runs[-1][2] += nt - t
    else:
        runs.append([v, t, nt - t])

ok = True


def bad(s):
    global ok
    ok = False
    print("FAIL", s)


us = lambda n: n / CLK * 1e6                       # noqa: E731
within = lambda n, nom: abs(us(n) - nom) <= 0.1 * nom   # noqa: E731

if runs[0][0] == 0 and runs[0][1] == 0 and runs[0][2] > CLK * 1e-3:
    bad("initial low run longer than 1 ms")
if runs[-1][0] != 1:
    bad("line not high at end of recording")
# a low run at clock 0 is the reset level, not a mark
i = 1 if runs[0][0] == 0 and runs[0][1] == 0 else 0
frames = []
GAP = 3000                                         # us: a space this long ends a frame
while i < len(runs):
    lv, t, n = runs[i]
    if lv == 1:
        i += 1
        continue
    if not within(n, 2400):
        bad(f"start mark {us(n):.1f} us at clock {t}")
    start, bits = t, []
    i += 1
    if i >= len(runs):
        bad("frame truncated")
        break
    if not within(runs[i][2], 600):
        bad(f"start space {us(runs[i][2]):.1f} us at clock {runs[i][1]}")
    i += 1
    while i < len(runs) and runs[i][0] == 0:
        m = runs[i][2]
        if within(m, 1200):
            bits.append(1)
        elif within(m, 600):
            bits.append(0)
        else:
            bad(f"bit mark {us(m):.1f} us at clock {runs[i][1]}")
        if i + 1 >= len(runs):
            bad("ends low")
            i += 1
            break
        sp = runs[i + 1][2]
        i += 2
        if us(sp) > GAP or i >= len(runs):
            break                                  # trailing idle after last bit
        if not within(sp, 600):
            bad(f"space {us(sp):.1f} us at clock {runs[i - 1][1]}")
    frames.append((start, bits))


def lsb(v, n):
    return [v >> k & 1 for k in range(n)]


exp = []
for m in msgs:
    b = lsb(m["command"], 7) + lsb(m["address"], 8 if m["bits"] == 15 else 5)
    if m["bits"] == 20:
        b += lsb(m["extended"], 8)
    exp.append(b)
if len(frames) != len(exp):
    bad(f"{len(frames)} frames, expected {len(exp)}")
for k, ((s, b), e) in enumerate(zip(frames, exp)):
    if b != e:
        bad(f"frame {k}: got {b} want {e}")
    if k and s - frames[k - 1][0] < 40.5e-3 * CLK:
        bad(f"frame {k} only {(s - frames[k - 1][0]) / CLK * 1e3:.3f} ms after previous")
for k, (s, b) in enumerate(frames):
    print(f"frame {k} at clock {s}, {len(b)} bits"
          + (f", {(s - frames[k - 1][0]) / CLK * 1e3:.3f} ms after previous" if k else ""))
lens = sorted({r[2] for r in runs[1:]})
print("distinct run lengths (clocks):", lens[:12])
print("last change at clock", ch[-1][0], ";", "OK" if ok else "FAILED")
sys.exit(0 if ok else 1)
