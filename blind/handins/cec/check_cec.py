"""My own CEC checker, written from TASK.md (not part of the hand-in's function).

    python3 handin/cec/check_cec.py [N_MSGS] [SEED] [--follower]

Runs handin.py through kit/blindkit.run (the judge's host-word rule) on the
bench, records uio pin 0 on every change, decodes CEC frames and checks every
timing limit of TASK.md. --follower adds a follower model at every address
0-14 that pulls the ACK bit low until 1.5 ms after its falling edge for
directly addressed frames (slow: the bench then steps every clock in Python).
"""
import asyncio
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(TOP, "kit"))
import petribench                                   # noqa: E402
import blindkit                                     # noqa: E402

MS = 50_000                                         # clocks per ms


class Rec:
    def __init__(self):
        self.changes, self.last, self.n = [], None, 0

    def step(self, w):
        self.step_n(w, 1)

    def step_n(self, w, k):
        v = w & 1
        if v != self.last:
            self.changes.append((self.n, v))
            self.last = v
        self.n += k


class Follower:
    """Watches pin 0; tracks frames from the wire alone; ACKs direct frames."""

    def __init__(self):
        self.n = 0
        self.prev = 1
        self.fall = None
        self.hold_until = -1
        self.bitidx = None          # bit index within frame after start bit
        self.bits = []
        self.direct = False
        self.eom = False

    def step(self, w):
        lv = w & 1
        t = self.n
        low = 0
        if self.prev == 1 and lv == 0:          # falling edge
            self.fall = t
            if self.bitidx is not None:
                pos = self.bitidx % 10
                if pos == 9 and self.direct:     # ACK bit
                    self.hold_until = t + int(1.5 * MS)
        if self.prev == 0 and lv == 1 and self.fall is not None:   # rising
            d = t - self.fall
            if 3.4 * MS <= d <= 4.0 * MS:
                self.bitidx, self.bits = 0, []
            elif self.bitidx is not None:
                pos = self.bitidx % 10
                b = 1 if d < 1.05 * MS else 0
                if pos < 8:
                    self.bits.append(b)
                if self.bitidx == 7:
                    dst = int("".join(map(str, self.bits[4:8])), 2)
                    self.direct = dst != 15
                if pos == 8:
                    self.eom = b == 1
                self.bitidx += 1
                if pos == 9 and self.eom:
                    self.bitidx = None
        if t < self.hold_until:
            low = 1
        self.prev = lv if not low else lv
        self.n += 1
        return low


def decode(changes, end):
    """changes: [(clock, level)] of the line. Returns (frames, errors)."""
    falls = []      # (fall clock, low duration)
    lv, fall = 1, None
    for t, v in changes:
        if v == 0 and lv == 1:
            fall = t
        elif v == 1 and lv == 0 and fall is not None:
            falls.append((fall, t - fall))
        lv = v
    if lv == 0:
        falls.append((fall, end - fall))
    errs, frames = [], []
    i = 0
    last_ack = None
    while i < len(falls):
        t, d = falls[i]
        if not (3.5 * MS <= d <= 3.9 * MS):
            errs.append(f"@{t}: expected start bit, low {d / MS:.3f} ms")
            i += 1
            continue
        if last_ack is None:
            if t < 12 * MS:
                errs.append(f"first start at {t / MS:.3f} ms < 12 ms")
        elif t - last_ack < 19.2 * MS:
            errs.append(f"@{t}: free time {(t - last_ack) / MS:.3f} ms from ACK < 19.2")
        if i + 1 >= len(falls):
            errs.append(f"@{t}: start bit with nothing after")
            break
        p = falls[i + 1][0] - t
        if not (4.3 * MS <= p <= 4.7 * MS):
            errs.append(f"@{t}: start period {p / MS:.3f} ms")
        i += 1
        blocks, acks = [], []
        while True:
            if i + 10 > len(falls):
                errs.append(f"@{t}: frame cut short")
                i = len(falls)
                break
            bits = []
            for k in range(10):
                ft, fd = falls[i + k]
                if k < 9:
                    if 0.4 * MS <= fd <= 0.8 * MS:
                        bits.append(1)
                    elif 1.3 * MS <= fd <= 1.7 * MS:
                        bits.append(0)
                    else:
                        errs.append(f"@{ft}: bad low {fd / MS:.3f} ms")
                        bits.append(None)
                else:
                    acks.append(0 if fd >= 1.05 * MS else 1)
            for k in range(10):
                ft = falls[i + k][0]
                last_bit = (k == 9 and bits[8] == 1)
                if not last_bit:
                    if i + k + 1 >= len(falls):
                        errs.append(f"@{ft}: no next bit")
                        continue
                    p = falls[i + k + 1][0] - ft
                    if not (2.05 * MS <= p <= 2.75 * MS):
                        errs.append(f"@{ft}: bit period {p / MS:.3f} ms")
            byte = 0
            for b in bits[:8]:
                byte = byte << 1 | (b or 0)
            blocks.append(byte)
            last_ack = falls[i + 9][0]
            i += 10
            if bits[8] == 1:
                break
            if len(blocks) >= 16:
                errs.append(f"@{t}: more than 16 blocks")
                break
        frames.append((blocks, acks, t))
    return frames, errs


def random_msgs(n, seed):
    rng = random.Random(seed)
    out = []
    for k in range(n):
        s = rng.randrange(16)
        d = rng.choice([x for x in range(16) if x != s])
        L = rng.choice([0, 1, 2, 3, 15, rng.randrange(16)])
        out.append({"src": s, "dst": d, "data": [rng.randrange(256) for _ in range(L)]})
    return out


class H:
    def __init__(self, msgs):
        self.MAX_CLOCKS, self.TAIL_CLOCKS = 195_950_000, 1000

    def payload_bits(self, msg):
        return 8 + 8 * len(msg["data"])


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(args[0]) if args else 5
    seed = int(args[1]) if len(args) > 1 else 1
    msgs = random_msgs(n, seed)
    b = petribench.Bench("feat-safe")
    rec = b.monitor(Rec())
    fol = None
    if "--follower" in sys.argv:
        fol = b.gpio(Follower())
    A = blindkit.load(os.path.join(HERE, "handin.py"), "handin")
    problems, log = asyncio.run(blindkit.run(b, H(msgs), A, msgs))
    print("host:", log)
    print("problems:", problems or "none")
    frames, errs = decode(rec.changes, rec.n)
    ok = not problems and not errs and len(frames) == len(msgs)
    for m, f in zip(msgs, frames):
        want = [(m["src"] << 4) | m["dst"]] + m["data"]
        if f[0] != want:
            ok = False
            print("MISMATCH", want, f[0])
        if fol and m["dst"] != 15 and any(f[1]):
            ok = False
            print("ACK not seen low", f[1])
        if fol and m["dst"] == 15 and not all(f[1]):
            ok = False
            print("broadcast ACK low", f[1])
    print(f"{len(frames)} frames decoded of {len(msgs)}, {rec.n} clocks "
          f"({rec.n / 195_950_000:.0%} of cap)")
    for e in errs[:20]:
        print("ERR", e)
    print("OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
