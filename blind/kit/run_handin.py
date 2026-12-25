"""The programmer's runner: run your hand-in on the model, record the pins.

    python3 kit/run_handin.py <proto> MSGS.json [--trace OUT.txt]
                              [--tail N] [--max N] [--preset P] [--core fast|plain]

MSGS.json is a list of {"msg": <one message, as TASK.md defines it>,
"bits": <its payload bits, as TASK.md counts them>}. The runner loads
handin/<proto>/handin.py and does exactly what the final judge does with it:
setup(bench), send(bench, msg) for each message, finish(bench) if you define
it, then --tail idle clocks (default 1000). It applies the judge's host-word
rule: it prints the host writes each send() used and its limit, and any rule
broken.

--trace writes every pin change: one line "<clock> <value in hex>" each time
the 24-bit pin value changes (bits 0-7 uio, 8-14 uo_out[0..6], 16-23 ui_in as
devices drive it), starting at clock 0, the first clock after reset. One
clock is one sample at the chip clock TASK.md gives. Nothing here decodes the
protocol: checking the waveform is up to you.

Pins 8-14 start low, or high if setup() calls bench.reset(start_high=True)
before anything else. It prints which.

--core plain runs sw/petri/model.py itself, about 90,000 clocks a second. The
default is the same model in C (petricore.c), checked equal to it.
"""
import argparse
import asyncio
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, "..")
sys.path.insert(0, HERE)
import petribench                               # noqa: E402  (puts sw/ on the path)
import blindkit                                 # noqa: E402


class Recorder:
    def __init__(self, bench):
        self.bench, self.changes, self.last, self.n = bench, [], None, 0

    def step(self, wires):
        self.step_n(wires, 1)

    def step_n(self, wires, k):
        v = wires & 0xFFFF | (self.bench.ui_drive & 0xFF) << 16
        if v != self.last:
            self.changes.append((self.n, v))
            self.last = v
        self.n += k


class _Msgs:
    """Stands in for the hidden test: payload bits in message order."""

    def __init__(self, bits, max_clocks, tail):
        self._bits, self.MAX_CLOCKS, self.TAIL_CLOCKS = iter(bits), max_clocks, tail

    def payload_bits(self, msg):
        return next(self._bits)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("proto")
    ap.add_argument("msgs")
    ap.add_argument("--trace")
    ap.add_argument("--tail", type=int, default=1000)
    ap.add_argument("--max", type=int, default=50_000_000)
    ap.add_argument("--preset", default=None)
    ap.add_argument("--core", default="fast", choices=("fast", "plain"))
    ap.add_argument("--handin", default=None, help=argparse.SUPPRESS)
    a = ap.parse_args()
    items = json.load(open(a.msgs))
    msgs = [it["msg"] for it in items]
    H = _Msgs([int(it["bits"]) for it in items], a.max, a.tail)
    A = blindkit.load(a.handin or os.path.join(TOP, "handin", a.proto, "handin.py"), "handin")
    b = petribench.Bench(a.preset, core=a.core)
    rec = b.monitor(Recorder(b))
    problems, log = asyncio.run(blindkit.run(b, H, A, msgs))
    for phase, used, limit in log:
        print(f"{phase}: {used} host writes (limit {limit})")
    print(f"{b.cycles} clocks, {len(rec.changes)} pin changes, preset {b.cfg.name}, "
          f"pins 8-14 started {'high' if b.start_high else 'low'}")
    if a.trace:
        with open(a.trace, "w") as f:
            for n, v in rec.changes:
                f.write(f"{n} {v:06x}\n")
        print("trace:", a.trace)
    print("host rule: " + ("OK" if not problems else "BROKEN: " + "; ".join(problems[:6])))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
