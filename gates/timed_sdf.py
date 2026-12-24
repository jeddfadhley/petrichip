"""The layout's SDF with negative HOLD and REMOVAL numbers replaced, for OSS CVC.

    timed_sdf.py IN.sdf OUT.sdf [CELL EXTRA_NS]

A negative hold lets data move a little before the edge. CVC cannot run that: it takes
the absolute value. This writes the absolute value openly, so where the library allows
data to move 0.1 ns before the edge, the run demands that it stays 0.1 ns after it.
That is stricter than the library, and a 0 would have switched the check off.
REMOVAL becomes 0, which is off: every number is negative and CVC's $removal looks in
the wrong direction (check_cells.v, G and H).
CELL EXTRA_NS adds EXTRA_NS to that cell's delay: the control for hold.
"""
import re, sys

s = open(sys.argv[1]).read()
count = {}


def positive(m):
    v = [float(x) for x in m[3].split(":")]
    count[m[1]] = [a + b for a, b in zip(count.get(m[1], [0, 0]), (1, max(v) <= 0))]
    return f"({m[1]} {m[2]} ({':'.join('%.3f' % (0 if m[1] == 'REMOVAL' else abs(x)) for x in v)}))"


s = re.sub(r"\((HOLD|REMOVAL) (\(\w+ \w+\) \(\w+ \w+\)) \(([-\d.:]+)\)\)", positive, s)
for k, (n, z) in count.items():
    print(f"{k}: {n} numbers, {z} of them zero or negative")
if len(sys.argv) > 3:
    at = s.index(f"(INSTANCE {sys.argv[3]})"); end = s.index("(CELLTYPE", at)
    add = lambda m: ":".join("%.3f" % (float(x) + float(sys.argv[4])) for x in m[0].split(":"))
    new = re.sub(r"[-\d.]+:[-\d.]+:[-\d.]+", add, s[at:end])
    assert new != s[at:end]
    s = s[:at] + new + s[end:]
    print(f"{sys.argv[3]} slowed by {sys.argv[4]} ns")
open(sys.argv[2], "w").write(s)
