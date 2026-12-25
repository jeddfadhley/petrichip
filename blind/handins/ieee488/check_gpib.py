"""Self-check: run the hand-in under the judge's host rule against a model of
the listeners' acceptor handshake (TASK.md "The other side"), record every pin
on every clock, decode the recording and check TASK.md's limits.

    python3 handin/ieee488/check_gpib.py [seed] [nmsgs]
"""
import asyncio
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "kit"))
import petribench                     # noqa: E402
import blindkit                       # noqa: E402

NRFD, NDAC, DAV, EOI, ATN = 0, 1, 2, 3, 4
DIO = [5, 6, 7, 8, 9, 10, 11, 12]
LINES = sum(1 << p for p in DIO) | 1 << EOI | 1 << ATN
T1 = 100


class Listener:
    """Combined AH of all listeners. Delays in clocks (20 ns)."""

    def __init__(self, rng, fast=False):
        self.rng, self.fast = rng, fast
        self.nrfd_low, self.ndac_low = False, True      # ready
        self.ev = []                                     # (clock, line, low)
        self.t = 0
        self.prev_dav = 1

    def step(self, w):
        dav = w >> DAV & 1
        r = self.rng
        if self.prev_dav and not dav:                   # DAV true
            self.ev.append((self.t + r.randint(1, 5), "nrfd", True))
            hi = 30 if self.fast else 400
            self.ev.append((self.t + r.randint(25, hi), "ndac", False))
        if not self.prev_dav and dav:                   # DAV false
            self.ev.append((self.t + r.randint(1, 5), "ndac", True))
            hi = 40 if self.fast else r.choice([40, 300, 2500])
            self.ev.append((self.t + r.randint(15, hi), "nrfd", False))
        self.prev_dav = dav
        keep = []
        for e in self.ev:
            if e[0] <= self.t:
                setattr(self, e[1] + "_low", e[2])
            else:
                keep.append(e)
        self.ev = keep
        self.t += 1
        return (self.nrfd_low << NRFD) | (self.ndac_low << NDAC)


class Rec:
    def __init__(self):
        self.s = []

    def step(self, w):
        self.s.append(w)


class H:
    MAX_CLOCKS = 50_000_000
    TAIL_CLOCKS = 3000

    def __init__(self, rng, fast):
        self.rng, self.fast = rng, fast

    def payload_bits(self, m):
        return 8 * (len(m["cmd"]) + len(m["data"])) + 1

    def peers(self, bench):
        bench.gpio(Listener(self.rng, self.fast))


def gen(rng, n):
    out = []
    for _ in range(n):
        nc = rng.choice([0, 0, 1, 2, 4, 8, rng.randint(0, 8)])
        nd = rng.choice([0, 1, 3, 5, 96, rng.randint(0, 96)])
        if nc + nd == 0:
            nc = 1
        cmd = [rng.randint(0, 0x7F) for _ in range(nc)]
        data = [rng.randint(0, 255) for _ in range(nd)]
        out.append({"cmd": cmd, "data": data, "end": bool(data) and rng.random() < 0.6})
    return out


def check(s, msgs):
    err = []
    bit = lambda w, p: w >> p & 1       # noqa: E731
    if not (bit(s[0], DAV) and bit(s[0], EOI) and bit(s[0], ATN)):
        err.append("DAV/EOI/ATN not high at clock 0")
    got, i, n = [], 1, len(s)
    last_rise = 0
    atn_idle_since = []                 # did ATN go false between handshakes
    atn_false_seen = True
    for t in range(n):
        if not bit(s[t], ATN) and not bit(s[t], EOI):
            err.append(f"{t}: ATN and EOI true together")
            break
    for t in range(1, n):
        if bit(s[t], ATN):
            atn_false_seen = True
        if bit(s[t - 1], DAV) and not bit(s[t], DAV):           # DAV true at t
            if not bit(s[t], NRFD) or not bit(s[t - 1], NRFD):
                err.append(f"{t}: DAV true while NRFD true")
            v = s[t] & LINES
            for u in range(max(0, t - T1), t):
                if s[u] & LINES != v:
                    err.append(f"{t}: lines changed {t - u} clocks before DAV (T1)")
                    break
            u = t
            while u < n and not bit(s[u], DAV):
                if s[u] & LINES != v:
                    err.append(f"{u}: lines changed while DAV true")
                    break
                u += 1
            if u >= n:
                err.append(f"{t}: DAV never false")
                break
            if s[u] & LINES != v:
                err.append(f"{u}: lines changed on the clock DAV went false")
            if not bit(s[u - 1], NDAC) or not bit(s[u], NDAC):
                err.append(f"{u}: DAV false before NDAC false")
            byte = sum((1 - bit(v, p)) << k for k, p in enumerate(DIO))
            got.append((byte, 1 - bit(v, ATN), 1 - bit(v, EOI), atn_false_seen))
            atn_false_seen = bool(bit(s[u], ATN))
    exp = []
    for m in msgs:
        bs = [(b, 1, 0) for b in m["cmd"]]
        bs += [(b, 0, int(m["end"] and k == len(m["data"]) - 1)) for k, b in enumerate(m["data"])]
        exp.append(bs)
    flat = [x for bs in exp for x in bs]
    if [g[:3] for g in got] != flat:
        k = next((k for k, (a, b) in enumerate(zip([g[:3] for g in got], flat)) if a != b),
                 min(len(got), len(flat)))
        err.append(f"bytes differ at #{k}: got {got[k:k+3]} want {flat[k:k+3]} "
                   f"(got {len(got)}, want {len(flat)})")
    else:   # ATN false between messages
        k = 0
        for mi, bs in enumerate(exp):
            if mi and bs and not got[k][3]:
                err.append(f"message {mi}: ATN not false between messages")
            k += len(bs)
    if not bit(s[-1], ATN) or not bit(s[-1], EOI) or not bit(s[-1], DAV):
        err.append("bus not idle at the end")
    return err, len(got)


async def main(seed, nmsgs, fast):
    rng = random.Random(seed)
    msgs = gen(rng, nmsgs)
    msgs[0] = {"cmd": [63, 69, 39, 127], "data": [72, 105, 10], "end": True}
    A = blindkit.load(os.path.join(HERE, "handin.py"), "handin")
    b = petribench.Bench("feat-safe")
    rec = b.monitor(Rec())
    h = H(rng, fast)
    problems, log = await blindkit.run(b, h, A, msgs)
    err, nb = check(rec.s, msgs)
    worst = max(u - l for _, u, l in log if l is not None) if log else 0
    print(f"seed {seed}: {len(msgs)} msgs, {nb} bytes, {b.cycles} clocks, "
          f"host problems {problems}, words margin min {-worst}, errors {len(err)}")
    for e in err[:10]:
        print("  ", e)
    return not err and not problems


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    ok = asyncio.run(main(seed, n, fast=seed % 2 == 0))
    sys.exit(0 if ok else 1)
