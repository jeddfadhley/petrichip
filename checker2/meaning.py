"""Does `after long N` keep the verdicts of the plain wait it stands for? Runs pn2 twice on random nets:
on the rows of the expansion, and with --meaning, where the row is one row with a free wait.
   python3 meaning.py [-n 8000] [--seed 0]"""
import argparse, collections, os, tempfile
import compare, gen
p = argparse.ArgumentParser(); p.add_argument("-n", type=int, default=8000); p.add_argument("--seed", type=int, default=0)
o = p.parse_args()
with tempfile.TemporaryDirectory() as d:
    fs = []
    for i in range(o.n):
        t = gen.text(o.seed + i, False, True)
        if "long" in t:
            fs.append(f"{d}/{i}.pn")
            with open(fs[-1], "w", newline="") as f: f.write(t)
    cmd = [os.path.join(compare.HERE, "pn2"), "--batch", "--levels", "--max-states", "20000"]
    a, b = compare.runs(cmd, fs), compare.runs(cmd + ["--meaning"], fs)
    n = collections.Counter(); show = {}
    for f in fs:
        if a[f][0] != "ACCEPT" or b[f][0] != "ACCEPT" or a[f][1] == b[f][1]: continue      # refused, or no long wait reached
        if "I" in a[f][4] + b[f][4]: n["over the bound"] += 1; continue
        k = "; ".join(f"{x}: rows {u}, plain wait {v}" for x, u, v in zip(compare.NAMES + ["mutex"], list(a[f][4]) + [a[f][5]], list(b[f][4]) + [b[f][5]]) if u != v) or "same verdicts"
        n[k] += 1
        t = open(f).read(); show[k] = min(show.get(k, t), t, key=len)
for k, v in n.most_common(): print(v, k)
for k, t in show.items():
    if k != "same verdicts": print("\n" + k + "\n" + t)
