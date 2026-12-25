"""NEC decoder/checker written from TASK.md. Usage: decode.py trace.txt msgs.json"""
import json, sys

CLK = 20e-9
tr = [l.split() for l in open(sys.argv[1])]
msgs = [it["msg"] for it in json.load(open(sys.argv[2]))]
ch = [(int(n), int(v, 16) >> 8 & 1) for n, v in tr]
# pin-8 level intervals
iv, last = [], None
for n, lv in ch:
    if last is None or lv != last[1]:
        if last is not None:
            iv.append((last[1], last[0], n))
        last = (n, lv)
end = last
errs = []
def near(x, ref, what):
    if abs(x - ref) > 0.05 * ref:
        errs.append(f"{what}: {x*1e6:.1f}us vs {ref*1e6:.1f}us")
# first level must be high; first low must be >= 10 ms after start
assert ch[0][1] == 1 or iv[0][0] == 1, "starts low"
lows = [(a, b) for lv, a, b in iv if lv == 0]
if end[1] == 0:
    errs.append("ends low")
if iv and iv[0][0] == 0:
    lows = lows[1:]  # initial low before setup (should not happen)
print("first mark at", lows[0][0] * CLK * 1e3, "ms; high before:",
      (lows[0][0] - (iv[0][1] if iv[0][0] == 1 else iv[0][2])) * CLK * 1e3)
T = 562.5e-6
# group into transmissions: a leader mark (~9 ms)
tx, i = [], 0
while i < len(lows):
    a, b = lows[i]
    d = (b - a) * CLK
    near(d, 9e-3, f"leader mark @{a}")
    sp = (lows[i + 1][0] - b) * CLK
    if sp > 3.4e-3:
        near(sp, 4.5e-3, "leader space")
        bits = []
        j = i + 1
        for k in range(33):
            ma, mb = lows[j]
            near((mb - ma) * CLK, T, f"mark {k}")
            if k == 32:
                break
            s = (lows[j + 1][0] - mb) * CLK
            if abs(s - T) <= 0.05 * T:
                bits.append(0)
            elif abs(s - 3 * T) <= 0.05 * 3 * T:
                bits.append(1)
            else:
                errs.append(f"bad space {s}")
            j += 1
        # stop burst must be followed by long idle
        if j + 1 < len(lows) and (lows[j + 1][0] - lows[j][1]) * CLK < 10e-3:
            errs.append("extra marks after stop")
        by = [sum(bits[8 * q + t] << t for t in range(8)) for q in range(4)]
        tx.append(("F", a, by))
        i = j + 1
    else:
        near(sp, 2.25e-3, "repeat space")
        ma, mb = lows[i + 1]
        near((mb - ma) * CLK, T, "repeat mark")
        tx.append(("R", a, None))
        i += 2
# compare with expected
exp = []
for m in msgs:
    A, C = m["address"], m["command"]
    exp.append(("F", [A & 255, A >> 8, C, C ^ 255]))
    exp += [("R", None)] * m["repeats"]
if [(k, b) for k, _, b in tx] != exp:
    errs.append(f"content mismatch:\n got {[(k,b) for k,_,b in tx]}\n exp {exp}")
for p, q in zip(tx, tx[1:]):
    gap = (q[1] - p[1]) * CLK
    if q[0] == "R":
        near(gap, 108e-3, "repeat cycle")
    elif gap < 0.95 * 108e-3:
        errs.append(f"frame too early {gap}")
    print(f"{p[0]}->{q[0]} start gap {gap*1e3:.4f} ms")
print(len(tx), "transmissions;", "OK" if not errs else "ERRORS:\n" + "\n".join(errs))
# exact durations summary
from collections import Counter
print(Counter(((lv, b - a) for lv, a, b in iv if (b - a) < 600000)).most_common(12))
