"""The judging path on known-good and known-bad signals. No net is involved.

    python3 blind/invented/selfcheck.py [--jobs 2] [--out FILE] [id ...]

A stand-in core plays a waveform on pins 0-3 in place of the chip. Everything
else is the round's own path: judge.py's judge(), the bench, the host rule, the
seed, the cut at the end of setup() and both decoders. Before that cut the core
drives every wire to the wrong level, so a judge that did not cut would fail.

For every candidate whose files are here:
  must PASS   the inventor's encoder at random timing, through the whole path;
              the same at each timing corner, and in range scaled (decoders)
  must FAIL   the wire faults flip, shift and cut (blind/vendor/controls.py);
              the inventor's broken signals; an idle chip; the good signal
              against another seed's messages; one host word too many;
              a pin write in send()
  reported    12 damaged copies (the earlier round's own damage). A copy can
              still be a valid signal, so these need not all fail.
"""
import argparse
import concurrent.futures as cf
import importlib.util
import json
import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("inv_judge", os.path.join(HERE, "judge.py"))
IJ = importlib.util.module_from_spec(_s)
_s.loader.exec_module(IJ)
J, HID, C = IJ.J, IJ.HID, IJ.HID.C
SETUP = 50_000                                  # clocks setup() takes; a load takes about 49,000
POWER_UP = 16                                   # clocks the bench runs before clock 0
HANDIN = """async def setup(bench):
    await bench.run({setup} - bench.cycles)


async def send(bench, msg):
    await bench.push(0, 0)
{extra}

async def finish(bench):
    await bench.run(max(0, {end} - bench.cycles))
"""


class Player:
    """A core for petribench.Bench that plays samples instead of running a net."""
    name = "player"

    def __init__(self, samples, idle, nwires):
        base = POWER_UP + SETUP
        wrong = idle ^ ((1 << nwires) - 1)
        self.at, self.val = [0, base], [wrong, samples[0]]      # wrong levels until setup() returns
        for i in range(1, len(samples)):
            if samples[i] != samples[i - 1]:
                self.at.append(base + i)
                self.val.append(samples[i])
        self.reset()

    def reset(self, start_high=False):
        self.t = self.k = 0

    def out(self):
        return self.val[self.k] | 0xFF << 16

    def run(self, ui, uio, n):
        was, t0 = self.out(), self.t
        while self.k + 1 < len(self.at) and self.at[self.k + 1] <= t0 + n:
            self.k += 1
            self.t = self.at[self.k]
            if self.out() != was:
                return self.t - t0, self.out()
        self.t = t0 + n
        return n, self.out()

    def close(self):
        pass


def play(pid, samples, H, extra="", wires=False):
    """judge() on a played signal."""
    J.make_core = lambda *a, **k: Player(samples, C.idle_value(H.ref), len(H.ref.WIRES))
    with tempfile.TemporaryDirectory(dir=os.path.join(HERE, "build")) as d:
        path = os.path.join(d, "handin.py")
        with open(path, "w") as f:
            f.write(HANDIN.format(setup=SETUP, end=SETUP + len(samples), extra=extra))
        return J.judge(pid, handin=path, beacon="selfcheck", wires=wires)


def one(pid):
    H = HID.Hidden(pid)
    msgs = H.messages(random.Random(f"{pid}-petri:selfcheck"))      # what judge() will draw
    if pid == HID.PRACTICE:
        msgs = H.messages(random.Random(f"{pid}-petri:practice"))
    good = H.ref.encode(msgs, random.Random(f"{pid}:timing"), None)
    H.start = 0
    rows = []

    def note(name, want, got, why=""):
        rows.append([name, want, got, str(why)[:160]])
    ok = lambda s, m=msgs: "PASS" if H.verdict(s, m)[0] else "FAIL"      # noqa: E731
    r = play(pid, good, H, wires=True)
    note("good, whole path", "PASS", r["verdict"], "" if r["verdict"] == "PASS" else J.reason(r))
    for name, v, what in r.get("wire_faults", ()):
        note(f"wire {name}", "FAIL", v, what)
    for c in H.ref.CORNERS:
        note(f"corner {c}", "PASS", ok(H.ref.encode(msgs, random.Random(f"{pid}:timing"), c)))
    s, what = C.scaled_nominal(H.ref, msgs, f"{pid}:timing")
    note(what, "PASS", ok(s))
    for name, f in sorted(H.ref.BROKEN.items()):
        note(f"broken {name}", "FAIL", ok(f(msgs, random.Random(f"{pid}:broken:{name}"))))
    idle = [C.idle_value(H.ref)] * 200_000
    r = play(pid, idle, H)
    note("idle chip, whole path", "FAIL", r["verdict"], J.reason(r))
    other = H.messages(random.Random(f"{pid}:another seed"))
    note("another seed's messages", "FAIL", ok(good, other))
    over = "    for _ in range(40):\n        await bench.push(0, 0)\n"
    r = play(pid, good, H, extra=over)
    note("host words over the limit", "FAIL", r["verdict"], J.reason(r))
    r = play(pid, good, H, extra="    await bench.write(bench.rm['PIN_OUT'], 0)\n")
    note("pin write in send()", "FAIL", r["verdict"], J.reason(r))
    prng = random.Random(f"{pid}:damage")
    for i in range(12):
        s, what = C.perturb(H.ref, good, C.KINDS[i % len(C.KINDS)], prng)
        note(f"damage {what}", "-", ok(s))
    return pid, len(good), rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--out")
    a = ap.parse_args()
    here = [p for p in HID.candidates() if not HID.unsealed(p)]
    absent = [p for p in HID.candidates() if p not in here]
    res, bad, dam, n = {}, 0, [0, 0], [0, 0]
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        for pid, size, rows in ex.map(one, a.ids or [HID.PRACTICE, *here]):
            res[pid] = {"good_samples": size, "checks": rows}
            wrong = [r for r in rows if r[1] != "-" and r[1] != r[2]]
            d = [r for r in rows if r[1] == "-"]
            for r in rows:
                if r[1] != "-":
                    n[r[1] == "FAIL"] += 1
            dam[0] += sum(r[2] == "FAIL" for r in d)
            dam[1] += len(d)
            bad += len(wrong)
            print(f"{'ok ' if not wrong else 'BAD'} {pid}: {len(rows) - len(d)} checks, {size} samples; damaged "
                  f"copies rejected {sum(r[2] == 'FAIL' for r in d)} of {len(d)}", flush=True)
            for r in wrong + [r for r in d if r[2] == "PASS"]:
                print("     ", *r, flush=True)
    print(f"{len(res)} protocols: {n[0]} signals that must pass, {n[1]} that must fail, {bad} wrong verdicts; "
          f"damaged copies rejected: {dam[0]} of {dam[1]}")
    if absent:
        print(f"not checked, files not public: {' '.join(absent)}")
    if a.out:
        with open(a.out, "w") as f:
            json.dump(res, f, indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
