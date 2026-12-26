"""Runs pn2 on the 78 nets of the finished blind round and compares it with the first checker's recorded verdicts.
Done after the grades; it reads the hand-ins and the records and changes neither.
   PYTHONPATH=sw python3 checker2/blind_check.py               the table, in Markdown
   options: ID ...          only these hand-ins      --max-states N   search bound (10,000,000, as in the records)
            --seconds N     time limit for one net   --mb N           memory limit for one net
            --free-pins     pn2's own reading of the pins: any level for any row (question Q1)
            --first         run the first checker of this tree too, in place of its records (slow for the two largest)
            --logs DIR      keep every full report
Two processes at most. Exit code 1 if a net disagrees or a control is wrong."""
import argparse, concurrent.futures, glob, hashlib, os, re, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
PARTS = [("blind", "blind/handins", "blind/results/pncheck"), ("invented", "blind/invented/handins", "blind/invented/results/pncheck")]
NAMES = ["one token", "pin", "counter", "channel", "mutex", "deadlock", "home"]
KEYS = [("1-safety", "no token arrives"), ("pin-driver", "no two actions on one pin"), ("counter-action", "no two rows on one counter"),
        ("channel-action", "no two rows on one channel"), ("mutex", "mutex"), ("deadlock freedom", "no deadlock"), ("home-state", "home can always")]
PRACTICE = "r5pwb"                              # the organiser's practice net, not one of the 68

def limited(cmd, seconds, mb):
    """Output and exit code of one process; the code is 'time' or 'memory' if a limit stopped it."""
    with tempfile.TemporaryFile("w+") as out:
        p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "sw")}, cwd=ROOT)
        start = time.time(); code = None; pause = 0.02
        while p.poll() is None:
            time.sleep(pause); pause = min(1, pause * 1.5)
            rss = subprocess.run(["ps", "-o", "rss=", "-p", str(p.pid)], capture_output=True, text=True).stdout.strip()
            if rss and int(rss) > mb * 1024: code = "memory"
            elif time.time() - start > seconds: code = "time"
            if code: p.kill(); p.wait(); break
        out.seek(0)
        return out.read(), p.returncode if code is None else code

def parse(text, which):
    """States, dead states, waits and one letter per property (P, F, I; ? if the text lacks the line)."""
    if re.search(r"^REJECTED", text, re.M): return {"refused": re.search(r"^REJECTED.*", text, re.M)[0]}
    m = re.search(r"^states (\d+)(.*?), dead \w+ (\d+), pin waits (\d+)", text, re.M)
    r = {"states": int(m[1]) if m else None, "counts": tuple(int(m[i]) for i in (1, 3, 4)) if m else None}
    got = [[] for _ in KEYS]
    for v, title in re.findall(r"^(PASS|FAIL|INCOMPLETE)\s+(.*)", text, re.M):
        for g, k in zip(got, KEYS):
            if title.startswith(k[which]): g.append(v[0])
    r["v"] = ["".join(g) if g or i == 4 else "?" for i, g in enumerate(got)]
    return r

def word(r):
    if "refused" in r: return "refused"
    if "stopped" in r: return "not finished: " + r["stopped"] + " limit"
    f = [n for n, v in zip(NAMES, r["v"]) if "F" in v]
    some = any(c in v for v in r["v"] for c in "I?")
    return ("FAIL: " + ", ".join(f) if f else "") + ("; rest not finished" if f and some else "not finished" if some else "" if f else "PASS")

def compare(a, b):
    if "refused" in a or "refused" in b: return "agree" if ("refused" in a) == ("refused" in b) else "DISAGREE"
    if "stopped" in a or "stopped" in b: return "not finished"
    open_ = False
    for x, y in zip(a["v"], b["v"]):
        if "?" in x + y: open_ = True; continue
        if len(x) != len(y): return "DISAGREE"
        for p, q in zip(x, y):
            if "I" in p + q: open_ = True
            elif p != q: return "DISAGREE"
    return "not finished" if open_ else "agree" if a["counts"] == b["counts"] else "DISAGREE (counts)"

def sealed():
    want = {}
    for f in ("blind/HANDINS.sha256", "blind/invented/HANDINS.sha256"):
        for l in open(os.path.join(ROOT, f)): h, n = l.split(maxsplit=1); want[n.strip()] = h
    return want

def main():
    p = argparse.ArgumentParser()
    p.add_argument("ids", nargs="*"); p.add_argument("--max-states", type=int, default=10_000_000)
    p.add_argument("--seconds", type=int, default=1800); p.add_argument("--mb", type=int, default=8000)
    p.add_argument("--free-pins", action="store_true"); p.add_argument("--first", action="store_true"); p.add_argument("--logs")
    o = p.parse_args()
    work = tempfile.TemporaryDirectory(); pn2 = os.path.join(work.name, "pn2")
    subprocess.run(["c++", "-O2", "-std=c++17", "-o", pn2, os.path.join(HERE, "pn2.cpp")], check=True)
    levels = [] if o.free_pins else ["--levels"]
    def second(net):
        out, code = limited([pn2, *levels, "--max-states", str(o.max_states), net], o.seconds, o.mb)
        if code in ("time", "memory"): return out, {"stopped": code}
        if code not in (0, 1): raise SystemExit(f"pn2 broke on {net}, exit code {code}: {out[-300:]}")
        return out, parse(out, 1)
    def first(net):
        out, code = limited([sys.executable, "-m", "petri.pncheck", "--preset", "feat-safe", "--max-states", str(o.max_states), net], o.seconds, o.mb)
        if code in ("time", "memory"): return out, {"stopped": code}
        if code not in (0, 1): raise SystemExit(f"pncheck broke on {net}, exit code {code}: {out[-300:]}")
        return out, parse(out, 0)

    # controls: a net that must pass and copies of it that must fail, each on the property it breaks, for both checkers
    good = open(os.path.join(ROOT, "nets/uart_tx.pn")).read()
    controls = [("passes", good, "PASS")]
    small = "place A* B*\npin X = 3\nchan D = 0 in X lsb\ncounter n reload 1\n"
    controls += [("two tokens in one place", small + "home {A}\nA -> B\nB -> A after 9\n", "one token"), ("two rows on one pin", small + "A -> A do X high\nB -> B do X high\n", "pin"),
                 ("two rows on one counter", small + "A -> A do dec n\nB -> B do dec n\n", "counter"), ("two rows on one channel", small + "A -> A do load D\nB -> B do shift D\n", "channel"),
                 ("two groups marked", small + "mutex {A} {B}\nA -> A\nB -> B\n", "mutex"), ("dead end", "place A* B\nterminal {A}\nhome {B}\nA -> B\n", "deadlock"),
                 ("home lost", "place A* B\nA -> B\nB -> B\n", "home")]
    wrong = 0
    for i, (name, text, want) in enumerate(controls):
        net = os.path.join(work.name, f"control{i}.pn"); open(net, "w").write(text)
        for tool, f in (("pn2", second), ("pncheck", first)):
            out, r = f(net); said = word(r)
            if said != (want if want == "PASS" else "FAIL: " + want): wrong += 1; print(f"control WRONG: {tool}, {name}: {said}\n{out}", file=sys.stderr)
    print(f"controls: {len(controls)} nets, 1 must pass and {len(controls) - 1} must fail, both checkers: {wrong} wrong answers\n", flush=True)
    if wrong: return 1

    want = sealed(); jobs = []
    for part, nets, records in PARTS:
        for d in sorted(os.listdir(os.path.join(ROOT, nets))):
            if d == PRACTICE or (o.ids and d not in o.ids): continue
            rec = open(os.path.join(ROOT, records, d + ".txt")).read()
            names = re.findall(r"^== (\S+\.pn): ", rec, re.M); found = [os.path.basename(x) for x in glob.glob(os.path.join(ROOT, nets, d, "*.pn"))]
            if names != found: raise SystemExit(f"{d}: the record names {names}, the folder holds {found}")
            net = f"{nets}/{d}/{names[0]}"
            if hashlib.sha256(open(os.path.join(ROOT, net), "rb").read()).hexdigest() != want.get(net): raise SystemExit(f"{net} is not the sealed file")
            jobs.append((part, d, net, rec))
    if not o.ids and len(jobs) != 78: raise SystemExit(f"{len(jobs)} nets, not 78")

    def one(job):
        part, d, net, rec = job
        t = time.time(); out, b = second(net); t = time.time() - t
        if o.first: rec, a = first(net)
        else: a = parse(rec, 0)
        if o.logs:
            os.makedirs(o.logs, exist_ok=True)
            for tool, text in (("pn2", out), ("pncheck", rec)): open(os.path.join(o.logs, f"{part}-{d}.{tool}.txt"), "w").write(text)
        return part, d, a, b, compare(a, b), t
    tally = {}
    print("| Net | pncheck | pn2 | States, pncheck | States, pn2 | Result |\n|---|---|---|---|---|---|")
    num = lambda r: f"{r['states']:,}" if r.get("states") is not None else "not in the record" if "v" in r else "-"
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        for part, d, a, b, k, t in ex.map(one, jobs):
            tally[k] = tally.get(k, 0) + 1
            print(f"| {d} | {word(a)} | {word(b)} | {num(a)} | {num(b)} | {k} |", flush=True)
            print(f"{d}: pn2 {t:.1f} s", file=sys.stderr)
    print("\n" + ", ".join(f"{k}: {n}" for k, n in sorted(tally.items())))
    return any(k.startswith("DISAGREE") for k in tally)
if __name__ == "__main__": sys.exit(main())
