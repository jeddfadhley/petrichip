"""The programmer's sandbox: build it, audit it, bring the hand-in home.

    python3 blind/round.py make  <proto> <dir> [--preset P] [--dirty]
    python3 blind/round.py files <proto>              # what a sandbox holds
    python3 blind/round.py leaks                      # nets or pool names in those files
    python3 blind/round.py check <proto> <dir> <logdir>   # the audit, after the session
    python3 blind/round.py back  <proto> <dir>        # -> blind/handins/<proto>/

The hand-in reviewer goes through the same commands under the name `reviewer`
(all 68 hand-ins, before the seed; -> blind/results/review.md) or
`reviewer-dry` (the practice hand-in and a planted one with host help).

A sandbox holds the task sheet, the manual, the assembler, the model and
pncheck (sw/petri), the bench and the runner. It holds no net library, no
tests, no hidden test, no decoder and no notes. `make` refuses a pool
protocol until blind/FROZEN.txt exists and names the preset; only the made-up
practice protocol r5pwb can be built before that.
"""
import ast
import os
import re
import shutil
import subprocess
import sys

BLIND = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BLIND)
sys.path.insert(0, BLIND)
sys.path.insert(0, os.path.join(BLIND, "kit"))
import isolation                                               # noqa: E402

PRACTICE = "r5pwb"
FROZEN = os.path.join(BLIND, "FROZEN.txt")
PETRI = ["__init__.py", "asm.py", "config.py", "model.py", "pncheck.py"]
KIT = ["petribench.py", "petricore.c", "blindkit.py", "run_handin.py"]
COPIED = ["drafts/manual.md", "sw/petri", "blind/kit", "blind/tasks", "blind/prompt-programmer.txt",
          "blind/round.py", "blind/isolation.py"]


def pool():
    return [ln.split()[0] for ln in open(os.path.join(BLIND, "pool.txt"))
            if ln.strip() and not ln.startswith("#")]


def sources(proto):
    """sandbox path -> the file it is a copy of."""
    import petribench
    petribench.library()                # make sure the C core is compiled
    lib = petribench._lib._name
    out = {"TASK.md": os.path.join(BLIND, "tasks", f"{proto}.md"),
           "docs/manual.md": os.path.join(ROOT, "drafts", "manual.md"),
           "kit/petricore.dylib": lib}
    out.update({f"sw/petri/{f}": os.path.join(ROOT, "sw", "petri", f) for f in PETRI})
    out.update({f"kit/{f}": os.path.join(BLIND, "kit", f) for f in KIT})
    return out


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, check=True).stdout


REVIEWERS = {"reviewer": "results/review.md", "reviewer-dry": "results/dryrun/review.md"}
SEEDED = ["beacon.txt", "results/judge1", "results/judge2"]     # nothing judged yet


def reviewed(who):
    """name -> (hand-in folder, task sheet, audit). Exits if one is missing."""
    j = lambda *a: os.path.join(BLIND, *a)                      # noqa: E731
    if who == "reviewer-dry":
        sheet, audit = j("tasks", PRACTICE + ".md"), j("results", "dryrun", "audit.txt")
        return {PRACTICE: (j("handins", PRACTICE), sheet, audit),
                "r5pwb2": (j("practice", "planted", "r5pwb2"), sheet, None)}
    return {p: (j("handins", p), j("tasks", f"{p}.md"), j("results", f"audit-{p}.txt"))
            for p in pool()}


def reviewer_sources(who):
    """What the reviewer reads: rules, manual, sheets, hand-ins and audits.
    No hidden test, no decoder, no seed and no verdict."""
    out = {"PREREG.md": os.path.join(BLIND, "PREREG.md"),
           "docs/manual.md": os.path.join(ROOT, "drafts", "manual.md"),
           "kit/petribench.py": os.path.join(BLIND, "kit", "petribench.py")}
    for p, (folder, sheet, audit) in reviewed(who).items():
        out[f"tasks/{p}.md"] = sheet
        if audit:
            out[f"results/audit-{p}.txt"] = audit
        if not os.path.isdir(folder):
            sys.exit(f"no hand-in folder for {p}: {folder}")
        for d, dirs, files in os.walk(folder):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            for f in files:
                if not f.endswith((".pyc", ".DS_Store")):
                    path = os.path.join(d, f)
                    out[f"handins/{p}/{os.path.relpath(path, folder)}"] = path
    lost = [x for x in out.values() if not os.path.isfile(x)]
    if lost:
        sys.exit("missing: " + ", ".join(lost[:5]))
    return out


def make_reviewer(who, dest, preset, dirty):
    if who == "reviewer":
        words = open(FROZEN).read().split() if os.path.exists(FROZEN) else []
        if words[:1] != [preset] or dirty:
            sys.exit("the reviewer needs blind/FROZEN.txt and committed files")
        judged = [x for x in SEEDED if os.path.exists(os.path.join(BLIND, x))]
        if judged:
            sys.exit(f"too late: the review comes before the seed, and {judged} exist")
        if git("status", "--porcelain", "--", "blind", "drafts/manual.md").strip():
            sys.exit("uncommitted changes in blind/ or the manual")
    dest = os.path.abspath(dest)
    if os.path.exists(dest) or dest.startswith(ROOT + os.sep):
        sys.exit(f"{dest}: give a new directory outside the repository")
    src = reviewer_sources(who)
    for rel, path in src.items():
        out = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copyfile(path, out)
        os.chmod(out, 0o444)
    for d in ("review", ".tmp", ".access", ".harness"):
        os.makedirs(os.path.join(dest, d))
    with open(os.path.join(dest, ".harness", "sitecustomize.py"), "w") as f:
        f.write(isolation.SITECUSTOMIZE)
    shutil.copyfile(os.path.join(BLIND, "prompt-reviewer.txt"), os.path.join(dest, "PROMPT.txt"))
    with open(os.path.join(dest, "SOURCE.txt"), "w") as f:
        f.write(f"PetriChip blind round, {who}\ncommit {git('rev-parse', 'HEAD').strip()}\n")
    print(f"sandbox for {who}: {dest}, {len(src)} files")


def make(proto, dest, preset, dirty):
    if proto in REVIEWERS:
        return make_reviewer(proto, dest, preset, dirty)
    import petribench
    if preset not in petribench.PRESETS:
        sys.exit(f"no preset {preset}")
    if proto != PRACTICE:
        if proto not in pool():
            sys.exit(f"{proto} is not in the pool")
        words = open(FROZEN).read().split() if os.path.exists(FROZEN) else []
        if words[:1] != [preset]:
            sys.exit(f"the round is not open: blind/FROZEN.txt must exist and start with '{preset}'")
        if dirty:
            sys.exit("a pool sandbox is built from committed files only")
    st = git("status", "--porcelain", "--", *COPIED)
    if st.strip() and not dirty:
        sys.exit("uncommitted changes in what the sandbox copies:\n" + st)
    dest = os.path.abspath(dest)
    if os.path.exists(dest):
        sys.exit(f"{dest} exists; give a new directory")
    if dest.startswith(ROOT + os.sep):
        sys.exit("the sandbox must be outside the repository")
    if leaks():
        sys.exit("leak check failed")
    src = sources(proto)
    for rel, path in src.items():
        out = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copyfile(path, out)
    os.makedirs(os.path.join(dest, "handin", proto))
    for d in (".tmp", ".access", ".harness"):
        os.makedirs(os.path.join(dest, d))
    with open(os.path.join(dest, ".harness", "sitecustomize.py"), "w") as f:
        f.write(isolation.SITECUSTOMIZE)
    prompt = open(os.path.join(BLIND, "prompt-programmer.txt")).read()
    with open(os.path.join(dest, "PROMPT.txt"), "w") as f:
        f.write(prompt.replace("{proto}", proto).replace("{preset}", preset))
    with open(os.path.join(dest, "SOURCE.txt"), "w") as f:
        f.write(f"PetriChip blind round, programmer\npreset {preset}\ncommit {git('rev-parse', 'HEAD').strip()}"
                f"{' + uncommitted changes (dry run)' if st.strip() else ''}\n")
    for rel in src:                     # read-only
        os.chmod(os.path.join(dest, rel), 0o555 if rel.endswith(".dylib") else 0o444)
    os.chmod(os.path.join(dest, ".harness", "sitecustomize.py"), 0o444)
    print(f"sandbox for {proto}: {dest}, preset {preset}, {len(src)} files")


# ----- what the sandbox must not give away -----
ROW = re.compile(r"->.*\b(when|after|do)\b")


def leaks():
    """Net rows, or names of pool protocols, in the copied tools (not in the
    manual, whose worked examples are listed in README.md). Returns the
    number of net rows found."""
    names = [p for p in pool() if p not in ("counter", "timing", "parallel", "signature", "jitter", "can")]
    names += ["1-wire", "onewire", "ws2812", "neopixel", "gpib", "quadrature", "manchester", "modbus"]
    pat = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(map(re.escape, names)) + r")(?![A-Za-z0-9])", re.I)
    rows = 0
    for rel, path in sorted(sources(PRACTICE).items()):
        if rel in ("TASK.md", "docs/manual.md") or rel.endswith(".dylib"):
            continue
        for i, ln in enumerate(open(path), 1):
            if ROW.search(ln):
                rows += 1
                print(f"  net row? {rel}:{i}: {ln.strip()[:110]}")
            for m in sorted(set(x.lower() for x in pat.findall(ln)) - {"spi"}):
                print(f"  name {m!r} {rel}:{i}: {ln.strip()[:110]}")
    return rows


# ----- the audit -----
BENCH_API = {"load", "push", "send", "pop", "drain", "status", "tx_empty", "fifo", "write",
             "write_burst", "read", "read_burst", "run", "run_until", "reset", "cycles", "wires",
             "rm", "cfg", "gpio", "ui", "monitor"}


def bench_calls(path):
    """Uses of the bench outside its documented calls, for a person to review."""
    import petribench
    internal = set(dir(petribench.Bench("feat-safe")))
    tree = ast.parse(open(path).read())
    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    names = {a.arg for f in funcs for a in f.args.args if a.arg in ("bench", "b")}
    stored = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
              and isinstance(n.ctx, ast.Store)}
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in names:
            store = isinstance(n.ctx, ast.Store)
            if n.attr in BENCH_API and not store:
                continue
            if n.attr in stored and n.attr not in internal:
                continue                # the hand-in's own attribute
            out.append(f"line {n.lineno}: {'sets' if store else 'uses'} bench.{n.attr}")
        if isinstance(n, ast.Name) and n.id in ("setattr", "getattr", "vars", "exec", "eval", "__import__"):
            out.append(f"line {n.lineno}: uses {n.id}")
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            mod = getattr(n, "module", None) or ",".join(a.name for a in n.names)
            top = {m.split(".")[0] for m in mod.split(",")}
            if not top <= set(sys.stdlib_module_names) | {"petri"} or top & {"subprocess", "ctypes", "socket"}:
                out.append(f"line {n.lineno}: imports {mod}")
    return out


def check(proto, dest, logdir):
    dest = os.path.abspath(dest)
    if proto in REVIEWERS:
        isolation.audit(proto, dest, logdir, reviewer_sources(proto), own="review/")
        return
    isolation.audit(proto, dest, logdir, sources(proto))
    own = os.path.join(dest, "handin", proto)
    have = sorted(os.listdir(own))
    print(f"  hand-in: {', '.join(have) or 'nothing'}")
    if "handin.py" in have:
        try:
            odd = bench_calls(os.path.join(own, "handin.py"))
        except SyntaxError as e:
            odd = [f"handin.py does not parse: {e}"]
        print(f"  bench use outside its documented calls: {len(odd)}")
        for x in odd:
            print("   ", x)


def back(proto, dest):
    if proto in REVIEWERS:
        out = os.path.join(BLIND, REVIEWERS[proto])
        if os.path.exists(out):
            sys.exit(f"{out} exists; not overwriting a review")
        shutil.copyfile(os.path.join(dest, "review", "review.md"), out)
        print(f"copied -> {out}")
        return
    src = os.path.join(dest, "handin", proto)
    out = os.path.join(BLIND, "handins", proto)
    if not os.path.isfile(os.path.join(src, "handin.py")):
        print(f"warning: {src} has no handin.py", file=sys.stderr)
    if os.path.exists(out):
        sys.exit(f"{out} exists; not overwriting a hand-in")
    shutil.copytree(src, out, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    print(f"copied {src} -> {out}")


if __name__ == "__main__":
    args = sys.argv[1:]
    dirty = "--dirty" in args
    args = [x for x in args if x != "--dirty"]
    preset = "feat-safe"
    if "--preset" in args:
        i = args.index("--preset")
        preset = args[i + 1]
        del args[i:i + 2]
    try:
        cmd, rest = args[0], args[1:]
        if cmd == "make":
            make(rest[0], rest[1], preset, dirty)
        elif cmd == "files":
            for r in sorted(sources(rest[0])):
                print(r)
        elif cmd == "leaks":
            sys.exit(1 if leaks() else 0)
        elif cmd == "check":
            check(rest[0], rest[1], rest[2])
        elif cmd == "back":
            back(rest[0], rest[1])
        else:
            raise IndexError
    except IndexError:
        sys.exit(__doc__)
