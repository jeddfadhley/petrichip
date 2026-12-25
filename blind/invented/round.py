"""The programmer's sandbox for the invented protocols: blind/round.py itself,
with this folder's pool, sheets, prompt, hand-ins, results and FROZEN.txt.

    python3 blind/invented/round.py make|files|leaks|check|back ...    (as round.py)

A drawn protocol is refused until blind/invented/pool.txt (the draw) and
blind/invented/FROZEN.txt exist.
"""
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))


def load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


R = load("shared_round", os.path.join(os.path.dirname(HERE), "round.py"))
HID = load("inv_hidden", os.path.join(HERE, "hidden.py"))
SHARED_POOL, shared_leaks = R.pool(), R.leaks
R.BLIND, R.PRACTICE, R.FROZEN, R.pool = HERE, HID.PRACTICE, os.path.join(HERE, "FROZEN.txt"), HID.drawn
R.COPIED = R.COPIED + ["blind/invented"]
WIRE_FILES = ("SPEC.md", "ref.py", "dec2.py")


def leaks():
    """The shared check, plus the names of the 68 and of the invented
    protocols in the copied tools, and any hidden-test file in a sandbox."""
    rows = shared_leaks()
    names = set()
    for p in HID.candidates():
        f = os.path.join(HID.folder(p), "ref.py")
        if os.path.isfile(f):
            names.add(re.search(r'^NAME *= *["\']([\w-]+)', open(f).read(), re.M)[1].lower())
    src = R.sources(HID.PRACTICE)
    for rel, path in sorted(src.items()):
        if os.path.basename(path) in WIRE_FILES or "/pub/" in path:
            print(f"  hidden test in the sandbox: {rel}")
            rows += 1
        if rel == "TASK.md" or rel.endswith(".dylib"):
            continue
        for i, ln in enumerate(open(path), 1):
            for n in names:
                if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", ln.lower()):
                    print(f"  invented name {n!r} {rel}:{i}: {ln.strip()[:90]}")
                    rows += 1
    return rows


R.leaks = leaks

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--dirty"]
    dirty = len(args) != len(sys.argv) - 1
    preset = "feat-safe"
    if "--preset" in args:
        i = args.index("--preset")
        preset = args[i + 1]
        del args[i:i + 2]
    cmd, rest = (args or [""])[0], args[1:]
    if rest[:1] == ["reviewer-dry"]:
        sys.exit("the reviewer's control was the first part's; there is no second one")
    if cmd == "make" and len(rest) == 2:
        R.make(rest[0], rest[1], preset, dirty)
    elif cmd == "files" and rest:
        print("\n".join(sorted(R.sources(rest[0]))))
    elif cmd == "leaks":
        sys.exit(1 if leaks() else 0)
    elif cmd == "check" and len(rest) == 3:
        R.check(*rest)
    elif cmd == "back" and len(rest) == 2:
        R.back(*rest)
    else:
        sys.exit(__doc__)
