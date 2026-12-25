"""Own checker (not used by handin.py). Run from the repository root:
python3 handin/r5pwb/check.py  -> pncheck, then decode runs of random messages."""
import json, os, random, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "sw")
from petri import PRESETS, asm
from petri.pncheck import check_text
text = open("handin/r5pwb/pwb.pn").read()
rep = check_text(text, PRESETS["feat-safe"]); print(rep.text()); assert rep.ok
print(asm.assemble_full(text, PRESETS["feat-safe"]).symbols)
os.makedirs(".tmp", exist_ok=True)

def decode(path, total):
    ch = [(int(a), int(b, 16)) for a, b in (l.split() for l in open(path))]
    assert all(v & 0x7E00 == 0 for _, v in ch)      # no other output pin moves
    lv = []
    for t, v in ch:
        d = v >> 8 & 1
        if not lv or lv[-1][1] != d: lv.append((t, d))
    assert lv[0] == (0, 0) and lv[-1][1] == 0
    p = [(lv[i][0], lv[i + 1][0]) for i in range(1, len(lv), 2)]
    frames, seen = [], {}
    note = lambda k, x: seen.setdefault(k, set()).add(x)
    for i, (r, f) in enumerate(p):
        gap = r - p[i - 1][1] if i else 10**9
        w = f - r
        if gap >= 7500:
            assert 1750 <= w <= 2250, w
            frames.append([]); note("start", w)
            if i: note("gap", gap)
        else:
            assert 400 <= gap <= 600, gap
            assert 400 <= w <= 600 or 900 <= w <= 1100, w
            frames[-1].append(int(w > 750)); note("low", gap); note("bit%d" % (w > 750), w)
    assert total - p[-1][1] >= 7500
    note("tail", total - p[-1][1])
    assert all(len(f) % 8 == 0 for f in frames)
    return [[int("".join(map(str, f[i:i + 8])), 2) for i in range(0, len(f), 8)] for f in frames], seen

R = random.Random(5)
rb = lambda n: [R.randrange(256) for _ in range(n)]
sets = [[[0x80, 1, 255]], [[0]], [[255]], [[0] * 16, [255] * 16, [0], [255], [0] * 16],
        [rb(n) for n in range(1, 17)], [rb(1) for _ in range(30)]]
sets += [[rb(R.randint(1, 16)) for _ in range(R.randint(1, 30))] for _ in range(20)]

def job(j):
    k, core, msgs = j                               # own scratch files per job
    mf, tf = f".tmp/m{k}.json", f".tmp/t{k}.txt"
    with open(mf, "w") as f:
        json.dump([{"msg": m, "bits": 8 * len(m)} for m in msgs], f)
    o = subprocess.run([sys.executable, "kit/run_handin.py", "r5pwb", mf, "--preset", "feat-safe",
                        "--trace", tf, "--tail", "10000", "--max", "10000000", "--core", core],
                       capture_output=True, text=True)
    assert o.returncode == 0 and "host rule: OK" in o.stdout, o.stdout + o.stderr
    total = int(next(l for l in o.stdout.splitlines() if " clocks," in l).split()[0])
    got, seen = decode(tf, total)
    assert got == msgs, (k, core)
    return core, len(msgs), total, seen

jobs = [("plain", m) for m in sets[:4]] + [("fast", m) for m in sets]     # slowest first
with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as ex:
    res = list(ex.map(job, [(k, *j) for k, j in enumerate(jobs)]))
ext = {}
for *_, seen in res:
    for k, v in seen.items(): ext.setdefault(k, set()).update(v)
print(len(res), "runs OK,", sum(r[1] for r in res), "messages, longest", max(r[2] for r in res), "clocks")
print("min/max clocks:", {k: (min(v), max(v)) for k, v in ext.items()})
