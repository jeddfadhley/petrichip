"""Self-check (not part of the judged interface): run the hand-in under the
judge's host-word rule with a 93LC46B model on DO, record every pin on every
clock, decode it as Microwire and check the TASK.md limits.

    python3 handin/microwire/check_wave.py [n_random_msgs] [seed] [tsv_clocks]
"""
import asyncio
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(TOP, "kit"))
import petribench      # noqa: E402
import blindkit        # noqa: E402

CLK_NS = 20
T_WC, T_EC, T_WL = 6_000_000 // CLK_NS, 6_000_000 // CLK_NS, 15_000_000 // CLK_NS


class Eeprom:
    """93LC46B x16 model on uio[0]. DO released while CS low; READ data
    (dummy 0, then words) changes after SK rises; busy shows DO low while CS
    is high, after tsv clocks (before that DO is released = pulled up)."""

    def __init__(self, tsv=25):
        self.tsv, self.mem = tsv, [0xFFFF] * 64
        self.prev_cs = self.prev_sk = 0
        self.ewen, self.busy_until, self.n = False, 0, 0
        self.do_low, self.cs_since = False, 0
        self.bits, self.out = [], None
        self.errors = []

    def step(self, w):
        n, self.n = self.n, self.n + 1
        cs, sk, di = w >> 8 & 1, w >> 9 & 1, w >> 10 & 1
        if cs and not self.prev_cs:
            self.cs_since, self.bits, self.out = n, [], None
        if not cs and self.prev_cs:
            self._end(n)
        if cs and sk and not self.prev_sk:
            if n < self.busy_until:
                self.errors.append(f"clock {n}: SK rise while busy")
            self.bits.append(di)
            self._rise()
        self.prev_cs, self.prev_sk = cs, sk
        low = False
        if cs:
            if self.out is not None:
                low = self.out[0] == 0 if self.out else False
            elif not self.bits and n - self.cs_since >= self.tsv:
                low = n < self.busy_until
        return 1 if low else 0

    def _rise(self):
        b = self.bits
        if len(b) == 9 and b[1:3] == [1, 0]:
            a = int("".join(map(str, b[3:9])), 2)
            out = [0]
            for k in range(64):
                v = self.mem[(a + k) % 64]
                out += [v >> i & 1 for i in range(15, -1, -1)]
            self.out = out
        elif self.out is not None and len(b) > 9:
            self.out.pop(0)

    def _end(self, n):
        b = self.bits
        if len(b) < 9 or b[0] != 1:
            return
        op = b[1] * 2 + b[2]
        a = int("".join(map(str, b[3:9])), 2)
        d = int("".join(map(str, b[9:25])), 2) if len(b) >= 25 else None
        if op == 0:
            top = a >> 4
            if top == 3:
                self.ewen = True
            elif top == 0:
                self.ewen = False
            elif top == 2 and self.ewen:
                self.mem = [0xFFFF] * 64
                self.busy_until = n + T_EC
            elif top == 1 and self.ewen and d is not None:
                self.mem = [d] * 64
                self.busy_until = n + T_WL
        elif op == 1 and self.ewen and d is not None:
            self.mem[a] = d
            self.busy_until = n + T_WC
        elif op == 3 and self.ewen:
            self.mem[a] = 0xFFFF
            self.busy_until = n + T_WC


class Rec:
    def __init__(self):
        self.s = []

    def step(self, w):
        self.s.append(w)


def expected_bits(msg):
    c = msg["cmd"]
    hdr = {"READ": "10", "WRITE": "01", "ERASE": "11"}
    if c in hdr:
        bits = "1" + hdr[c] + format(msg["addr"], "06b")
    else:
        bits = "100" + {"EWEN": "11", "EWDS": "00", "ERAL": "10", "WRAL": "01"}[c] + "0000"
    if c in ("WRITE", "WRAL"):
        bits += format(msg["data"], "016b")
    if c == "READ":
        bits += "0" * (16 * msg["words"])
    return bits


def payload_bits(msg):
    return 8 + (16 if "data" in msg else 0) + (2 if msg["cmd"] == "READ" else 0)


def decode(samples, msgs):
    """Independent check of the pins against TASK.md."""
    errs = []
    cs = [w >> 8 & 1 for w in samples]
    sk = [w >> 9 & 1 for w in samples]
    di = [w >> 10 & 1 for w in samples]
    frames, i, N = [], 0, len(samples)
    if cs[0] or sk[0] or di[0]:
        errs.append("pins not idle low at clock 0")
    while i < N:
        if cs[i] and (i == 0 or not cs[i - 1]):
            j = i
            while j < N and cs[j]:
                j += 1
            frames.append((i, j))           # CS high on clocks i..j-1
            i = j
        else:
            i += 1
    if sk[0]:
        errs.append("SK high at start")
    for k in range(1, N):                   # SK may move only while CS high
        if sk[k] != sk[k - 1] and not cs[k] and not cs[k - 1]:
            errs.append(f"SK moved with CS low at {k}")
            break
    if len(frames) != len(msgs):
        errs.append(f"{len(frames)} CS-high periods for {len(msgs)} messages")
    busy_until, ewen = 0, False
    prev_end = None
    for fi, ((a, b), msg) in enumerate(zip(frames, msgs)):
        if sk[a] or sk[a - 1]:
            errs.append(f"frame {fi}: SK not low at CS rise")
        if sk[b - 1] or sk[b]:
            errs.append(f"frame {fi}: SK not low at CS fall")
        if prev_end is not None and a - prev_end < 250 / CLK_NS:
            errs.append(f"frame {fi}: TCSL {a - prev_end} clocks")
        prev_end = b
        rises = [k for k in range(a + 1, b) if sk[k] and not sk[k - 1]]
        falls = [k for k in range(a + 1, b + 1) if not sk[k] and sk[k - 1]]
        bits = "".join(str(di[k]) for k in rises)
        if bits != expected_bits(msg):
            errs.append(f"frame {fi} {msg}: bits {bits} != {expected_bits(msg)}")
        if rises and (rises[0] - a) * CLK_NS < 100:
            errs.append(f"frame {fi}: TCSS {rises[0] - a}")
        if rises and rises[0] < busy_until:
            errs.append(f"frame {fi}: start bit {busy_until - rises[0]} clocks too early (busy)")
        for r in rises:
            # DI stable 5 clocks before and after each rise (TDIS, TDIH)
            if len(set(di[r - 5:r + 5])) != 1:
                errs.append(f"frame {fi}: DI not stable around rise {r}")
                break
        for x, y in zip(rises, rises[1:]):
            if (y - x) * CLK_NS < 500:
                errs.append(f"frame {fi}: SK period {y - x}")
                break
        for r, f in zip(rises, falls):
            if (f - r) * CLK_NS < 250:
                errs.append(f"frame {fi}: SK high {f - r}")
                break
        for f, r in zip(falls, rises[1:]):
            if (r - f) * CLK_NS < 200:
                errs.append(f"frame {fi}: SK low {r - f}")
                break
        c = msg["cmd"]
        if c == "EWEN":
            ewen = True
        elif c == "EWDS":
            ewen = False
        elif ewen and c in ("WRITE", "ERASE", "ERAL"):
            busy_until = b + 6_000_000 // CLK_NS
        elif ewen and c == "WRAL":
            busy_until = b + 15_000_000 // CLK_NS
    return errs, frames


def random_msgs(rng, n):
    msgs = [{"cmd": "EWEN"}]
    for _ in range(n - 1):
        c = rng.choice(["EWEN", "EWDS", "ERAL", "WRAL", "ERASE", "WRITE", "READ", "READ", "WRITE"])
        m = {"cmd": c}
        if c in ("ERASE", "WRITE", "READ"):
            m["addr"] = rng.randrange(64)
        if c in ("WRAL", "WRITE"):
            m["data"] = rng.randrange(65536)
        if c == "READ":
            m["words"] = rng.randint(1, 4)
        msgs.append(m)
    return msgs


class H:
    MAX_CLOCKS, TAIL_CLOCKS = 10_000_000, 1000

    @staticmethod
    def payload_bits(m):
        return payload_bits(m)


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    tsv = int(sys.argv[3]) if len(sys.argv) > 3 else 25
    rng = random.Random(seed)
    if n == 0:
        msgs = [{"cmd": "EWEN"}, {"cmd": "WRITE", "addr": 63, "data": 43690},
                {"cmd": "READ", "addr": 63, "words": 1}, {"cmd": "WRAL", "data": 0x1234},
                {"cmd": "ERASE", "addr": 5}, {"cmd": "ERAL"}, {"cmd": "READ", "addr": 62, "words": 4},
                {"cmd": "EWDS"}, {"cmd": "WRITE", "addr": 0, "data": 1},
                {"cmd": "READ", "addr": 0, "words": 2}, {"cmd": "EWDS"}]
    else:
        msgs = random_msgs(rng, n)
    A = blindkit.load(os.path.join(HERE, "handin.py"), "handin")
    b = petribench.Bench("feat-safe")
    dev = b.gpio(Eeprom(tsv))
    rec = b.monitor(Rec())
    problems, log = asyncio.run(blindkit.run(b, H, A, msgs))
    errs, frames = decode(rec.s, msgs)
    errs += dev.errors
    print(f"{len(msgs)} msgs, {b.cycles} clocks, host rule: {problems or 'OK'}")
    print("max words used/limit:", max((u, l) for _, u, l in log if l is not None))
    print("frames:", len(frames), "errors:", len(errs))
    for e in errs[:20]:
        print("  ", e)
    return 1 if errs or problems else 0


if __name__ == "__main__":
    sys.exit(main())
