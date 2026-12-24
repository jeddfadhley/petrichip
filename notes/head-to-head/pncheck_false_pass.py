"""A false PASS of the first published pncheck (commit d4ece4a). It is fixed here.

A counter that the user names C1 but that sits at index 0: pncheck calls unnamed
counters C0 to C7, overwrites the reload value, and says 1-safety PASS for a net
that overflows on the chip model within ten clocks. The nets of
the head to head were checked again with the fix (HEAD-TO-HEAD.md).

In this folder:

    python3 pncheck_false_pass.py             # the checker here: not reproduced
    mkdir old && git -C ../.. archive d4ece4a sw | tar -x -C old
    python3 pncheck_false_pass.py old         # the first one: reproduced"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "sw"))
from petri import Model, PRESETS, asm  # noqa: E402
from petri.pncheck import check_text  # noqa: E402

cfg = PRESETS["feat-safe"]
# D already holds a token. B -> D overfills it, and needs the counter non-zero.
NET = """place A* B C D*
counter %s reload 3
A -> B do reload %s
B -> D when %s != 0
B -> C when %s == 0
C -> A
"""
out = {}
for name in ("n", "C1"):              # no index given: both land at index 0
    text = NET.replace("%s", name)
    line = [x for x in check_text(text, cfg).text().splitlines() if "1-safety" in x][0]
    m = Model(cfg).load(asm.assemble_full(text, cfg).words)
    faults = 0
    for _ in range(10):
        faults |= m.step(0).faults
    out[name] = ("PASS" in line, faults & 1)
    print(f"counter {name!r}: pncheck says {line.strip()!r}; chip model OVERFLOW = {faults & 1}")
assert out["n"] == (False, 1), "with an ordinary name the checker should catch it"
print("FALSE PASS reproduced" if out["C1"] == (True, 1) else "not reproduced at this commit")
