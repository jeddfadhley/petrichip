"""Reads the log of rerun.sh and fails unless the two checkers agreed, and unless the comparison could have noticed.
    sh checker2/rerun.sh HEAD | tee checker2.log; python3 checker2/gate.py checker2.log"""
import re, sys

log = open(sys.argv[1], encoding="utf-8").read()
bad = []

def num(what, pattern):
    m = re.search(pattern, log)
    if not m: bad.append(f"no line for: {what}"); return None
    return [int(x) for x in m.groups()]

def want(ok, text):
    print(("ok    " if ok else "WRONG ") + text)
    if not ok: bad.append(text)

for what, pattern, test in [
    ("small nets with a known answer", r"(\d+) small nets, (\d+) wrong", lambda n, w: n >= 40 and w == 0),
    ("library nets asked, compared, lines that differ", r"library nets: (\d+) asked, (\d+) compared, .*lines that differ: (\d+)", lambda a, n, d: a == n >= 20 and d == 0),
    ("random nets differ, accepted by one only", r"over the bound, (\d+) differ\n.*accepted by one only: (\d+)", lambda d, one: d == one),   # so no verdict differs
    ("random nets searched by both", r"searched to the end: (\d+);", lambda n: n >= 5000),
    ("nothing planted, answers differ", r"nothing planted: (\d+) of (\d+) answers differ", lambda d, n: d == 0 and n >= 1000),
]:
    got = num(what, pattern)
    if got is not None: want(test(*got), f"{what}: {got}")
want("both accept but the answers differ" not in log, "no net that both accept gets two answers")
planted = [int(x) for x in re.findall(r"^in p\w+: .*: (\d+) answers differ", log, re.M)]
want(len(planted) == 10 and min(planted, default=0) > 0, f"planted faults noticed: {sum(x > 0 for x in planted)} of {len(planted)}")
if bad: sys.exit("checker2: " + "; ".join(bad))
print("checker2: the two checkers agree")
