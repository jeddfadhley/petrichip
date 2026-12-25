"""Negative controls: broken hand-ins must FAIL, for the right reason.

    python3 blind/judge/negatives.py [proto] [--handins DIR] [--beacon B]
                                     [--cores fast,lockstep] [--preset P] [--out FILE]

It needs a hand-in that passes (default: the organiser's practice one). It
first judges that hand-in untouched, which must PASS, then these:

  idle chip      the host loads nothing and sends nothing
  no net         the hand-in's host code runs, but the net's rows are gone
  delays         each 'after N' in the net 25% longer, then 25% shorter, one at a
                 time (fast core; lockstep does the first one). A sheet may
                 allow one direction ("at least 150 us"), so each delay must
                 FAIL in at least one of the two; every verdict is printed
  forbidden      one PIN_OUT write in the first send(), of the value it holds
  token          one TOKEN_SET write of 0 in the first send()
  five words     finish() writes five words, one over its limit
  over budget    the first send() writes one word more than its limit
  wire faults    flip, shift and cut on the recorded trace (vendor/controls.py)
  model flipped  lockstep only: one model pad bit inverted on one clock
  wrong start    lockstep only: the model starts pins 8-14 at the opposite level
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import judge as J                                              # noqa: E402

WRAP = '''import importlib.util, os
_s = importlib.util.spec_from_file_location("inner", os.path.join(os.path.dirname(os.path.abspath(__file__)), "inner.py"))
A = importlib.util.module_from_spec(_s)
_s.loader.exec_module(A)
first = True


async def setup(bench):
    await A.setup(bench)


async def send(bench, msg):
    global first
    await A.send(bench, msg)
    if first:
        first = False
%s


async def finish(bench):
    if hasattr(A, "finish"):
        await A.finish(bench)
%s
'''
IDLE = "async def setup(bench):\n    pass\n\n\nasync def send(bench, msg):\n    pass\n"
# counter 7's reload value: no practice net uses it, so only the count breaks the rule
SPARE = "bench.rm['COUNTER'] + 7"


DELAY = re.compile(r"\bafter (\d+)")


def delays(src):
    """Every (file, index) of an 'after N' with a plain number in the nets."""
    out = []
    for name in sorted(os.listdir(src)):
        if name.endswith(".pn"):
            body = open(os.path.join(src, name)).read()
            out += [(name, m.start(1), m.end(1), int(m[1])) for m in DELAY.finditer(body)
                    if "#" not in body[body.rfind("\n", 0, m.start()) + 1:m.start()]]
    return out


def variants(src):
    """(name, build(dir) -> note, what the reason must contain)."""
    def copy(d):
        shutil.copytree(src, d, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))

    def idle(d):
        with open(os.path.join(d, "handin.py"), "w") as f:
            f.write(IDLE)
        return "nothing loaded, nothing sent"

    def nets(d, fn):
        note = "no .pn file"
        for name in sorted(os.listdir(d)):
            if name.endswith(".pn"):
                p = os.path.join(d, name)
                new, note = fn(open(p).read())
                with open(p, "w") as f:
                    f.write(new)
        return note

    def no_rows(d):
        copy(d)
        return nets(d, lambda t: ("\n".join(ln for ln in t.split("\n") if "->" not in ln.split("#")[0]),
                                  "every row removed"))

    def wrap(in_send, in_finish, note):
        def build(d):
            copy(d)
            os.rename(os.path.join(d, "handin.py"), os.path.join(d, "inner.py"))
            pad = lambda s, n: "\n".join(" " * n + x for x in s) or " " * n + "pass"   # noqa: E731
            with open(os.path.join(d, "handin.py"), "w") as f:
                f.write(WRAP % (pad(in_send, 8), pad(in_finish, 4)))
            return note
        return build
    return [
        ("idle chip", idle, "texts"),
        ("no net", no_rows, ""),
        ("forbidden", wrap(["await bench.write(bench.rm['PIN_OUT'], await bench.read(bench.rm['PIN_OUT']))"], [],
                           "writes PIN_OUT's own value back"), "host wrote PIN_OUT"),
        ("token", wrap(["await bench.write(bench.rm['TOKEN_SET'], 0)"], [], "TOKEN_SET of no token"),
         "host wrote TOKEN_SET"),
        ("five words", wrap([], [f"for _ in range(5):\n        await bench.write({SPARE}, 1)"],
                            "five spare counter writes in finish()"), "finish: "),
        ("over budget", wrap([f"for _ in range(SPARE_WORDS):\n            await bench.write({SPARE}, 1)"], [],
                             "spare counter writes past the limit"), "send #0: "),
    ]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("proto", nargs="?", default="r5pwb")
    ap.add_argument("--handins", default=os.path.join(J.BLIND, "practice", "organiser"))
    ap.add_argument("--beacon")
    ap.add_argument("--cores", default="fast,lockstep")
    ap.add_argument("--preset", default="feat-safe")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows, good = [], True
    src = os.path.join(os.path.abspath(a.handins), a.proto)

    def note(name, core, r_ok, verdict, why):
        nonlocal good
        good &= r_ok
        rows.append({"control": name, "core": core, "verdict": verdict, "as_wanted": r_ok, "why": why})
        print(f"{'ok ' if r_ok else 'BAD'} {core:9} {name:14} {verdict}  {why}", flush=True)

    for core in a.cores.split(","):
        r = J.judge(a.proto, core, a.preset, beacon=a.beacon, wires=True,
                    handin=os.path.join(src, "handin.py"))
        note("untouched", core, r["verdict"] == "PASS", r["verdict"], "" if r["verdict"] == "PASS" else J.reason(r))
        used, limit = r["host_words"][0]
        spare = limit + 1 - used
        for name, v, what in r.get("wire_faults", ()):
            note(f"wire {name}", core, v == "FAIL", v, what)
        for name, build, want in variants(src):
            with tempfile.TemporaryDirectory(dir=os.path.join(J.BLIND, "build")) as d:
                what = build(d)
                p = os.path.join(d, "handin.py")
                text = open(p).read()
                if "SPARE_WORDS" in text:      # exactly one word past the limit
                    with open(p, "w") as f:
                        f.write(text.replace("SPARE_WORDS", str(spare)))
                r = J.judge(a.proto, core, a.preset, beacon=a.beacon, handin=p)
            why = J.reason(r) if r["verdict"] == "FAIL" else ""
            note(name, core, r["verdict"] == "FAIL" and want in why, r["verdict"], f"[{what}] {why}")
        for name, i, j, n in delays(src)[:1 if core == "lockstep" else None]:
            got = []
            for new in (n * 5 // 4, n * 3 // 4):
                with tempfile.TemporaryDirectory(dir=os.path.join(J.BLIND, "build")) as d:
                    shutil.copytree(src, d, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
                    body = open(os.path.join(d, name)).read()
                    with open(os.path.join(d, name), "w") as f:
                        f.write(body[:i] + str(new) + body[j:])
                    r = J.judge(a.proto, core, a.preset, beacon=a.beacon, handin=os.path.join(d, "handin.py"))
                got.append((new, r["verdict"], J.reason(r) if r["verdict"] == "FAIL" else ""))
            ln = open(os.path.join(src, name)).read()[:i].count("\n") + 1
            note(f"delay line {ln}", core, any(v == "FAIL" for _, v, _ in got), "/".join(v for _, v, _ in got),
                 f"{name}: after {n} -> " + "; ".join(f"{k}: {v} {w[:90]}" for k, v, w in got))
        if core == "lockstep":
            r = J.judge(a.proto, core, a.preset, beacon=a.beacon, flip=100_000,
                        handin=os.path.join(src, "handin.py"))
            note("model flipped", core, r["verdict"] == "FAIL" and "RTL differs" in J.reason(r), r["verdict"],
                 J.reason(r) if r["verdict"] == "FAIL" else "")
            r = J.judge(a.proto, core, a.preset, beacon=a.beacon, wrong_start=True,
                        handin=os.path.join(src, "handin.py"))
            note("wrong start", core, r["verdict"] == "FAIL" and "RTL differs" in J.reason(r), r["verdict"],
                 J.reason(r) if r["verdict"] == "FAIL" else "")
    if a.out:
        with open(a.out, "w") as f:
            json.dump(rows, f, indent=1)
    print("all controls behaved" if good else "A CONTROL DID NOT BEHAVE")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
