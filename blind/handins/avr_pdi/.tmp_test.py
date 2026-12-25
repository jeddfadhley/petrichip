"""My own check: a PDI target model on the pins plus a waveform checker of
TASK.md's limits. Run from the repo root:  python3 handin/avr_pdi/.tmp_test.py [seed] [n]"""
import asyncio
import math
import os
import random
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "kit"))
import petribench   # noqa
import blindkit     # noqa

GTAB = [128, 64, 32, 16, 8, 4, 2, 2]


def parity(b):
    return bin(b).count("1") & 1


class Target:
    """PDI target. Samples DATA on CLK rise, changes DATA after CLK fall."""

    def __init__(self, bench, rng):
        self.b, self.rng = bench, rng
        self.prev_clk = None
        self.G = 128
        self.mode = "rx"            # rx | guard | tx | dead
        self.bits = []              # current rx frame bits
        self.rxbytes = []           # all bytes received
        self.instr = []             # bytes of current instruction
        self.need = None
        self.repeat = 0
        self.tx = []                # bits to send
        self.drive_low = 0
        self.errors = []
        self.replies = []
        self.cyc = 0
        self.ctrl = 0
        self.log = []

    def frame_bits(self, byte):
        return [0] + [byte >> k & 1 for k in range(8)] + [parity(byte), 1, 1]

    def got_byte(self, v):
        self.rxbytes.append(v)
        self.instr.append(v)
        ins = self.instr[0]
        op, sz1, sz0 = ins >> 5, (ins >> 2) & 3, ins & 3
        if op == 0:
            need = 1 + sz1 + 1
        elif op == 2:
            need = 1 + sz1 + 1 + sz0 + 1
        elif op == 1:
            need = 1
        elif op == 3:
            need = 1 + (sz0 + 1) * (self.repeat + 1)
        elif op in (4,):
            need = 1
        elif op == 5:
            need = 1 + sz0 + 1
        elif op == 6:
            need = 2
        else:
            need = 9
        if len(self.instr) < need:
            return
        self.log.append((self.cyc, [hex(x) for x in self.instr[:3]], self.G, self.repeat))
        reply = None
        if op == 0:
            reply = [self.rng.randrange(256) for _ in range(sz0 + 1)]
        elif op == 1:
            reply = [self.rng.randrange(256) for _ in range((sz0 + 1) * (self.repeat + 1))]
        elif op == 4:
            reply = [self.rng.randrange(256)]
        if op == 5:
            self.repeat = sum(b << (8 * k) for k, b in enumerate(self.instr[1:]))
        else:
            self.repeat = 0
        if op == 6 and (ins & 0xF) == 2:
            self.ctrl = self.instr[1]
            self.G = GTAB[self.instr[1] & 7]
        self.instr = []
        if reply is not None:
            self.replies.append(reply)
            self.tx = [1] * self.G
            for r in reply:
                self.tx += self.frame_bits(r)
            self.mode = "tx"

    def step(self, w):
        self.cyc += 1
        clk, dat = w >> 8 & 1, w & 1
        if self.prev_clk is None:
            self.prev_clk = clk
            return 0
        oe = self.b._out >> 16 & 1
        if self.drive_low and oe:
            self.errors.append(f"{self.cyc}: contention (chip drives while target drives low)")
        rise = clk and not self.prev_clk
        fall = (not clk) and self.prev_clk
        self.prev_clk = clk
        if self.mode == "dead":
            return 0
        if rise and self.mode == "rx":
            if not self.bits and dat == 1:
                pass
            else:
                self.bits.append(dat)
                if len(self.bits) == 12:
                    bb = self.bits
                    v = sum(bb[1 + k] << k for k in range(8))
                    if bb[9] != parity(v) or bb[10] != 1 or bb[11] != 1:
                        self.errors.append(f"{self.cyc}: bad frame {bb}")
                        self.mode = "dead"
                    self.bits = []
                    self.last_stop_rise = True
                    self.got_byte(v)
                    if self.mode == "tx":
                        self.wait_fall = True      # guard starts at the fall ending stop2
                        return 0
        if fall and self.mode == "tx":
            if getattr(self, "wait_fall", False):
                self.wait_fall = False
            if self.tx:
                bit = self.tx.pop(0)
                self.drive_low = 1 if bit == 0 else 0
            else:
                self.drive_low = 0
                self.mode = "rx"
        if rise and self.mode == "tx" and oe:
            self.errors.append(f"{self.cyc}: chip drives during reply/guard")
        return self.drive_low


class Rec:
    def __init__(self):
        self.s = []

    def step(self, w):
        self.s.append((w >> 8 & 1, w & 1))


def check(samples):
    errs = []
    clk = [c for c, _ in samples]
    dat = [d for _, d in samples]
    falls = [k for k in range(1, len(clk)) if clk[k - 1] and not clk[k]]
    rises = [k for k in range(1, len(clk)) if not clk[k - 1] and clk[k]]
    if not falls:
        return ["no falling edge"]
    f0 = falls[0]
    # 2,3: periods and phases
    for L in (falls, rises):
        for a, b in zip(L, L[1:]):
            if b - a > 5000:
                errs.append(f"period {b-a} at {a}")
    edges = sorted([(k, 0) for k in falls] + [(k, 1) for k in rises])
    for (a, _), (b, _) in zip(edges, edges[1:]):
        if b - a < 3:
            errs.append(f"phase {b-a} at {a}")
    # 4: data changes only while clk low
    for k in range(f0 + 1, len(dat)):
        if dat[k] != dat[k - 1] and clk[k] == 1:
            errs.append(f"data change while clk high at {k}")
            break
    # 1: 16 cycles high before first start bit (sampled at rises)
    rs = [k for k in rises if k > f0]
    n = 0
    for k in rs:
        if dat[k] == 0:
            break
        n += 1
    if n < 16:
        errs.append(f"only {n} high bits before first start")
    return errs, n


def gen(rng, n):
    msgs = []
    rep = None
    for _ in range(n):
        op = rng.choice(["LDS", "STS", "LD", "ST", "LDCS", "STCS", "REPEAT", "KEY"] if rep is None or rng.random() < 0.2 else ["LD", "ST"])
        if op in ("LDS", "STS"):
            a, d = rng.randint(1, 4), rng.randint(1, 4)
            m = {"op": op, "asize": a, "dsize": d, "addr": rng.randrange(256 ** a)}
            if op == "STS":
                m["value"] = rng.randrange(256 ** d)
        elif op in ("LD", "ST"):
            d = rng.randint(1, 4)
            items = (rep + 1) if rep is not None else 1
            m = {"op": op, "ptr": rng.randint(0, 2), "dsize": d}
            if op == "LD":
                m["items"] = items
            else:
                m["values"] = [rng.randrange(256 ** d) for _ in range(items)]
        elif op == "LDCS":
            m = {"op": op, "reg": rng.randint(0, 2)}
        elif op == "STCS":
            m = {"op": op, "reg": rng.randint(0, 2), "value": rng.randrange(256)}
        elif op == "REPEAT":
            m = {"op": op, "dsize": 1, "count": rng.randint(0, 63)}
        else:
            m = {"op": op, "key": rng.randrange(1 << 64)}
        rep = m["count"] if op == "REPEAT" else None
        msgs.append(m)
    return msgs


def nbytes(m):
    op = m["op"]
    if op == "LDS":
        return 1 + m["asize"]
    if op == "STS":
        return 1 + m["asize"] + m["dsize"]
    if op == "LD":
        return 1
    if op == "ST":
        return 1 + m["dsize"] * len(m["values"])
    if op == "LDCS":
        return 1
    if op == "STCS":
        return 2
    if op == "REPEAT":
        return 1 + m["dsize"]
    return 9


class H:
    MAX_CLOCKS = 200_000_000
    TAIL_CLOCKS = 1000

    def __init__(self, rng):
        self.rng = rng

    def payload_bits(self, m):
        return 8 * nbytes(m)

    def peers(self, bench):
        self.t = bench.gpio(Target(bench, self.rng))
        self.r = bench.monitor(Rec())


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    rng = random.Random(seed)
    msgs = gen(rng, n)
    if len(sys.argv) > 3:
        import json
        msgs = json.loads(sys.argv[3])
    import handin_mod
    h = H(random.Random(seed + 1000))
    b = petribench.Bench("feat-safe")
    A = blindkit.load(os.path.join(ROOT, "handin", "avr_pdi", "handin.py"), "handin")
    probs, log = asyncio.run(blindkit.run(b, h, A, msgs))
    exp = []
    for m in msgs:
        exp += A.encode(m)[0]
    t = h.t
    ok = t.rxbytes == exp
    errs, nhigh = check(h.r.s)
    print(f"seed {seed}: {len(msgs)} msgs, {b.cycles} clocks, host problems {probs}")
    print("  over budget:", [x for x in log if x[2] is not None and x[1] > x[2]])
    print("  bytes match:", ok, len(t.rxbytes), len(exp), " target errors:", t.errors[:5],
          " replies:", len(t.replies), "mode at end:", t.mode, "leftover tx:", len(t.tx))
    print("  waveform:", errs[:5], "high bits before first start:", nhigh)
    if "-v" in os.environ.get("V", ""):
        for x in t.log: print(x)
    return ok and not errs and not t.errors and not probs and t.mode == "rx"


if __name__ == "__main__":
    sys.modules["handin_mod"] = sys.modules[__name__]
    sys.exit(0 if main() else 1)
