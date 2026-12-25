"""My own checker (not part of the hand-in's runtime): runs handin.py under the
judge's glue with an LPC peripheral model on LAD, records every clock, then
checks the TASK.md timing limits and decodes the cycles.

    python3 handin/lpc/check_lpc.py [N_RANDOM] [SEED]
"""
import asyncio
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(TOP, "kit"))
import petribench  # noqa: E402
import blindkit    # noqa: E402

LAD, LFRAME, LCLK = 0xF, 1 << 8, 1 << 9


class Peripheral:
    """Samples on rising LCLK, changes LAD on falling LCLK. Answers I/O and
    memory reads: TAR (2 clocks), SYNC 0000, DATA (2), TAR 1111 then float."""

    def __init__(self):
        self.prev_clk = 0
        self.state, self.cnt = "idle", 0
        self.plan = []          # nibbles to drive, one per falling edge; None = float
        self.drive = None
        self.lframe_low_last = False

    def step(self, wires):
        clk = (wires >> 9) & 1
        if clk and not self.prev_clk:
            self.on_rise(wires)
        if not clk and self.prev_clk:
            self.drive = self.plan.pop(0) if self.plan else None
        self.prev_clk = clk
        if self.drive is None:
            return 0
        return (~self.drive) & 0xF

    def on_rise(self, w):
        lad, fr = w & 0xF, (w >> 8) & 1
        if not fr:
            self.state = "start" if lad == 0 else "idle"
            return
        if self.state == "start":
            if lad in (0x0, 0x4):
                self.state, self.cnt = "addr", 4 if lad == 0 else 8
            else:
                self.state = "idle"
        elif self.state == "addr":
            self.cnt -= 1
            if self.cnt == 0:
                self.state = "tar"
        elif self.state == "tar":
            # first host TAR clock seen; on the following falling edges:
            # (TAR2 float), SYNC, DATA lo, DATA hi, TAR 1111, then float
            d = random.randrange(256)
            self.plan = [None, 0x0, d & 0xF, d >> 4, 0xF, None]
            self.state = "idle"


class Rec:
    def __init__(self, bench):
        self.bench, self.samples = bench, []

    def step(self, wires):
        self.samples.append(wires)


class H:
    MAX_CLOCKS, TAIL_CLOCKS = 50_000_000, 1000

    def __init__(self, msgs):
        self.msgs = msgs

    def payload_bits(self, msg):
        return 17 if msg["cycle"] == "io" else 33

    def peers(self, bench):
        bench.gpio(Peripheral())


def check(samples, msgs):
    errs = []
    clk = [(w >> 9) & 1 for w in samples]
    first = clk.index(1)
    # LCLK phases
    i, n = first, len(clk)
    while i < n:
        j = i
        while j < n and clk[j] == clk[i]:
            j += 1
        if j < n or clk[i] == 1:
            ln = j - i
            if clk[i] == 1 and ln != 2 and j < n:
                errs.append(f"high phase {ln} at {i}")
            if clk[i] == 0 and ln < 2:
                errs.append(f"low phase {ln} at {i}")
        i = j
    for t in range(first + 1, n):
        a, b = samples[t - 1], samples[t]
        if (a ^ b) & LAD and not (clk[t - 1] == 0 and clk[t] == 0):
            errs.append(f"LAD change at {t} with LCLK {clk[t-1]}{clk[t]}")
        if (a ^ b) & LFRAME and not (clk[t] == 1 and clk[t - 1] == 1 and clk[t - 2] == 0):
            errs.append(f"LFRAME change at {t} not on 2nd high clock")
    # decode on rising edges
    rises = [(samples[t] & 0xF, (samples[t] >> 8) & 1) for t in range(first, n)
             if clk[t] and not clk[t - 1]]
    got, k = [], 0
    while k < len(rises):
        lad, fr = rises[k]
        if fr == 0:
            while k + 1 < len(rises) and rises[k + 1][1] == 0:
                k += 1
            if rises[k][0] != 0:
                errs.append(f"START nibble {rises[k][0]:x}")
                k += 1
                continue
            body = rises[k + 1:]
            if not body:
                errs.append("truncated after START")
                break
            ct = body[0][0]
            na = 4 if ct == 0 else 8 if ct == 4 else None
            if na is None:
                errs.append(f"bad cyctype {ct:x}")
                k += 1
                continue
            need = 1 + na + 2 + 1 + 2 + 2
            seg = body[:need]
            if len(seg) < need or any(f == 0 for _, f in seg):
                errs.append("cycle cut short / LFRAME low inside")
            addr = 0
            for x, _ in seg[1:1 + na]:
                addr = addr << 4 | x
            tar = [x for x, _ in seg[1 + na:3 + na]]
            sync = seg[3 + na][0] if len(seg) > 3 + na else None
            if tar != [0xF, 0xF] or sync != 0:
                errs.append(f"TAR {tar} SYNC {sync}")
            got.append({"cycle": "io" if ct == 0 else "mem", "addr": addr})
            k += 1 + need
        else:
            if lad != 0xF:
                pass
            k += 1
    if got != msgs:
        errs.append(f"decoded {len(got)} cycles, mismatch: "
                    f"{[ (g, m) for g, m in zip(got, msgs) if g != m][:3]}")
    return errs, got


def main():
    nr = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rng = random.Random(seed)
    msgs = [{"cycle": "mem", "addr": 0xFFFFFFF0}, {"cycle": "io", "addr": 0},
            {"cycle": "io", "addr": 0xFFFF}, {"cycle": "mem", "addr": 0},
            {"cycle": "mem", "addr": 0x12345678}, {"cycle": "io", "addr": 0xA55A}]
    for _ in range(nr):
        if rng.random() < .5:
            msgs.append({"cycle": "io", "addr": rng.randrange(1 << 16)})
        else:
            msgs.append({"cycle": "mem", "addr": rng.randrange(1 << 32)})
    A = blindkit.load(os.path.join(HERE, "handin.py"), "handin")
    core = os.environ.get("CORE", "fast")
    b = petribench.Bench("feat-safe", core=core)
    rec = b.monitor(Rec(b))
    problems, log = asyncio.run(blindkit.run(b, H(msgs), A, msgs))
    print("host:", problems or "OK", "max words", max(u for _, u, _ in log))
    print("STATUS: %04x" % asyncio.run(b.status()))
    errs, got = check(rec.samples, msgs)
    print(f"{len(rec.samples)} clocks, decoded {len(got)}/{len(msgs)}")
    print("errors:", errs[:10] or "none")


if __name__ == "__main__":
    main()
