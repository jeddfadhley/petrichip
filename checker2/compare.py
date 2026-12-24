"""Compares pn2 with a copy of pncheck on random nets.
   python3 compare.py SW_DIR [-n 6000] [--seed 0] [--max-states 3000] [--show 3] [--pn2 PATH] [--pn2-args=--levels] [--keep DIR]
Prints how many agree, each kind of difference with a count, and the smallest net found for each kind."""
import argparse, atexit, collections, concurrent.futures, os, re, shutil, subprocess, tempfile
import gen
HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = ["safety", "pin", "counter", "channel", "deadlock", "home"]

def runs(cmd, files, jobs=1):
    if jobs > 1 and len(files) >= 50:           # parts side by side, one process each
        with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
            out = {}
            for part in ex.map(lambda k: runs(cmd, files[k::jobs]), range(jobs)): out.update(part)
            return out
    p = subprocess.run(cmd, input="\n".join(files), capture_output=True, text=True, errors="replace")
    out = {l.split("\t")[0]: l.split("\t")[1:] for l in p.stdout.splitlines()}
    if p.returncode not in (0, 1) or set(out) != set(files):        # 1: some net fails or is refused
        raise SystemExit(f"{cmd[0]} stopped early, exit code {p.returncode}, {len(out)} of {len(files)} nets answered: {p.stderr[-800:]}")
    return out

def kind(a, b):
    """None if the two answers agree, else a short name for the difference. a is pn2, b is pncheck."""
    if a[0] != b[0]:
        why = a[2] if a[0] == "REJECT" else b[2] if len(b) > 2 and b[0] != "ACCEPT" else ""
        why = re.sub(r"^line \d+: ", "", why)
        why = re.sub(r"'[^']*'|\"[^\"]*\"", "..", why); why = re.sub(r"\b\d+\b", "#", why)
        why = re.sub(r"(place|constant|counter|pin|channel) \S+ (declared|is)", r"\1 .. \2", why)
        return f"pn2 {a[0]}, pncheck {b[0]}: {why[:70]}"
    if a[0] == "REJECT": return None
    if (a[4][5] == "I") != (b[4][5] == "I"): return f"only {'pn2' if a[4][5] == 'I' else 'pncheck'} stopped early"
    if a[4][5] == "I": return "bound"
    d = [f"{n}: pn2 {x}, pncheck {y}" for n, x, y in zip(NAMES, a[4], b[4]) if x != y]
    if a[5] != b[5]: d.append("mutex: " + ("count" if len(a[5]) != len(b[5]) else "/".join(sorted({f"pn2 {x}, pncheck {y}" for x, y in zip(a[5], b[5]) if x != y}))))
    if d: return "; ".join(d)
    if a[1:4] != b[1:4]: return "same verdicts, other counts"
    return None

class Pair:
    def __init__(s, o):
        s.sw, s.jobs = o.sw, o.jobs
        s.dir = tempfile.mkdtemp(prefix="cmp", dir=os.environ.get("TMPDIR"))
        atexit.register(shutil.rmtree, s.dir, ignore_errors=True)
        s.pn2 = [o.pn2, "--batch", "--max-states", str(o.max_states)] + o.pn2_args.split()
        s.old = ["python3", os.path.join(HERE, "first.py"), o.sw, str(o.max_states)]
    def ask(s, texts):
        fs = []
        for i, t in enumerate(texts):
            fs.append(f"{s.dir}/{i}.pn")
            with open(fs[-1], "w", newline="") as f: f.write(t)
        a, b = runs(s.pn2, fs), runs(s.old, fs, s.jobs)
        return [(a[f], b[f]) for f in fs]
    def judge(s, texts):
        """Asks the reference model about nets both tools accept."""
        fs = [f"{s.dir}/j{i}.pn" for i in range(len(texts))]
        for f, t in zip(fs, texts):
            with open(f, "w", newline="") as h: h.write(t)
        j = runs(["python3", os.path.join(HERE, "judge.py"), s.sw, "300000"], fs)
        return [j[f] for f in fs]
    def shrink(s, text, want):
        """Drop lines, then words, while the same difference stays. All tries of a round run together."""
        for cut in (lambda t: ["\n".join(ls[:i] + ls[i + 1:]) for ls in [t.split("\n")] for i in range(len(ls))],
                    lambda t: ["".join(w[:i] + w[i + 1:]) for w in [re.split(r"( +|[{},*\n]|->)", t)] for i in range(len(w)) if w[i]]):
            while True:
                tries = [x for x in cut(text) if x != text]
                good = [t for t, (a, b) in zip(tries, s.ask(tries)) if kind(a, b) == want] if tries else []
                if not good: break
                text = min(good, key=len)
        return text

def main():
    p = argparse.ArgumentParser()
    p.add_argument("sw"); p.add_argument("-n", type=int, default=6000); p.add_argument("--seed", type=int, default=0)
    p.add_argument("--max-states", type=int, default=3000); p.add_argument("--show", type=int, default=1)
    p.add_argument("--pn2", default=os.path.join(HERE, "pn2")); p.add_argument("--pn2-args", default="--levels")
    p.add_argument("--no-repeats", action="store_true", help="no group and no side of a row names a place twice"); p.add_argument("--jobs", type=int, default=2); p.add_argument("--one-sided", help="write every text that only one tool accepts to this file")
    p.add_argument("--forms", action="store_true", help="nets also use `after long` and `then`"); p.add_argument("--keep"); p.add_argument("--quiet", action="store_true")
    o = p.parse_args()
    texts = [gen.text(o.seed + i, not o.no_repeats, o.forms) for i in range(o.n)]
    pair = Pair(o)
    res = pair.ask(texts)
    groups = collections.defaultdict(list)
    tally = collections.Counter()
    for t, (a, b) in zip(texts, res):
        k = kind(a, b)
        groups[k].append(t)
        tally[f"pn2 {a[0]}"] += 1
        if a[0] == "ACCEPT" and k != "bound":
            for n, v in zip(NAMES, a[4]): tally[f"{n} {v}"] += 1
            for v in a[5]: tally[f"mutex {v}"] += 1
    print(f"{o.n} nets, seeds {o.seed}..{o.seed + o.n - 1}: {len(groups[None])} agree, {len(groups['bound'])} over the bound, "
          f"{sum(len(v) for k, v in groups.items() if k not in (None, 'bound'))} differ")
    done = sum(a[0] == b[0] == "ACCEPT" and "I" not in a[4] + b[4] for a, b in res)
    print(f"accepted by both and searched to the end: {done}; accepted by one only: {sum((a[0] == 'ACCEPT') != (b[0] == 'ACCEPT') for a, b in res)}")
    print("what the nets were:", ", ".join(f"{k} {v}" for k, v in sorted(tally.items())))
    if o.one_sided:
        with open(o.one_sided, "w") as f:
            for i, (t, (a, b)) in enumerate(zip(texts, res)):
                if (a[0] == "ACCEPT") != (b[0] == "ACCEPT"): f.write(f"=== seed {o.seed + i} | pn2 {' '.join(a)} | pncheck {' '.join(b)}\n{t}\n")
    split = [(t, a, b) for t, (a, b) in zip(texts, res) if a[0] == b[0] == "ACCEPT" and kind(a, b) not in (None, "bound")]
    if o.forms:
        used = [(bool(re.search(r"after\s+long\s", t)), bool(re.search(r"\sthen\s", t)), a[0] == b[0] == "ACCEPT") for t, (a, b) in zip(texts, res)]
        print("accepted by both with after long:", sum(l and ok for l, _, ok in used), " with then:", sum(t and ok for _, t, ok in used), " with both:", sum(l and t and ok for l, t, ok in used))
    if split and not o.quiet:
        who = collections.Counter()
        for (t, a, b), j in zip(split, pair.judge([t for t, _, _ in split])):
            who["too large to judge" if j[0] != "ACCEPT" else "pn2 right" if j == a else "pncheck right" if j == b else "both wrong"] += 1
        print(f"both accept but the answers differ: {len(split)}; the model says:", dict(who))
    if o.keep: os.makedirs(o.keep, exist_ok=True)
    for i, (k, v) in enumerate(sorted(((k, v) for k, v in groups.items() if k not in (None, "bound")), key=lambda x: -len(x[1]))):
        print(f"\n[{len(v)}] {k}")
        if o.quiet: continue
        for j, t in enumerate(sorted(v, key=len)[:o.show]):
            m = pair.shrink(t, k)
            print("\n".join("    | " + l for l in m.split("\n")))
            if o.keep: open(os.path.join(o.keep, f"{i:02d}_{j}.pn"), "w").write("# " + k + "\n" + m + "\n")
if __name__ == "__main__": main()
