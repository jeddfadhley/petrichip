"""Self-check for the SWIM hand-in (not used by the judge).

    python3 handin/swim/check_swim.py [seed] [count]

Runs handin.py through kit/blindkit.run (the judge's host-word rule) with an
STM8 target model on pin 0 written from TASK.md, records who pulls the line
low on every clock, then checks the recording against TASK.md's limits and
decodes the frames back into messages.
"""
import asyncio
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(TOP, "kit"))
import petribench   # noqa: E402
import blindkit     # noqa: E402

ACKD, SYNC_WAIT, SYNC_LEN = 138, 500, 800


class Target:
    """STM8 SWIM target, as TASK.md describes it. Also records the line."""

    def __init__(self, bench):
        self.b = bench
        self.n = 0
        self.my_low_until = -1
        self.pending = []            # (start, length) of pulls to come
        self.prev = 1
        self.fall_at = None
        self.lows = []               # host-level lows: (start, length)
        self.state = "entry"
        self.bits = []
        self.parity_fall = None
        self.rec_host = []           # run-length (start, level) of chip drive low
        self.rec_tgt = []
        self.last_h = self.last_t = None
        self.nack = 0
        self.frames = 0
        self.expect = 3              # bits in the next frame
        self.remaining = 0

    def _rec(self, host_low, tgt_low):
        if host_low != self.last_h:
            self.rec_host.append((self.n, host_low))
            self.last_h = host_low
        if tgt_low != self.last_t:
            self.rec_tgt.append((self.n, tgt_low))
            self.last_t = tgt_low

    def step(self, wires):
        o = self.b._out
        chip_low = bool((o >> 16 & 1) and not (o & 1))
        n = self.n
        # what do I drive this clock?
        tgt_low = False
        for s, ln in self.pending:
            if s <= n < s + ln:
                tgt_low = True
        self.pending = [(s, ln) for s, ln in self.pending if n < s + ln]
        self._rec(chip_low, tgt_low)
        line = 0 if (chip_low or tgt_low) else 1
        # the receiver watches the host's pulls (the line when I am not pulling)
        if not tgt_low:
            if self.prev == 1 and line == 0:
                self.fall_at = n
            elif self.prev == 0 and line == 1 and self.fall_at is not None:
                self._host_low(self.fall_at, n - self.fall_at, n)
                self.fall_at = None
        else:
            self.fall_at = None
        self.prev = line
        # ack timing: 138 after parity fall, or 12 after the line rises
        if self.parity_fall is not None and self.parity_rise is not None:
            at = max(self.parity_fall + ACKD, self.parity_rise + 12)
            if n + 1 == at:
                self.pending.append((at, 12 if self.ack_ok else 125))
                if not self.ack_ok:
                    self.nack += 1
                self.parity_fall = None
        self.n += 1
        return 1 if tgt_low else 0

    def _host_low(self, start, ln, rise):
        self.lows.append((start, ln))
        if self.state == "entry":
            # entry: checked by the checker; here, enter sync after the 9th low
            if len(self.lows) == 9:
                self.state = "sync"
                self.pending.append((rise + SYNC_WAIT, SYNC_LEN))
                self.state = "frames"
            return
        if ln > 64 * 6.25:
            self.bits = []
            return
        bit = 1 if ln < 11 * 6.25 else 0
        self.bits.append((bit, start))
        if len(self.bits) == self.expect + 2:
            b = [x for x, _ in self.bits]
            data = b[1:-1]
            par = 0
            for x in data:
                par ^= x
            ok = b[0] == 0 and b[-1] == par
            if self.expect == 3:
                ok = ok and data == [0, 1, 0]
            self.ack_ok = ok
            self.parity_fall = start
            self.parity_rise = rise
            v = 0
            for x in data:
                v = v << 1 | x
            self.frames += 1
            self._frame(v)
            self.bits = []

    def _frame(self, v):
        if self.expect == 3:
            self.expect, self.remaining, self.need_n = 8, None, True
            return
        if self.need_n:
            self.need_n = False
            self.remaining = v + 3
            return
        self.remaining -= 1
        if self.remaining == 0:
            self.expect = 3


def runs(rec, end):
    out = []
    for i, (s, lv) in enumerate(rec):
        e = rec[i + 1][0] if i + 1 < len(rec) else end
        out.append((s, e - s, lv))
    return out


def check(t, msgs, end):
    errs = []
    host = [(s, ln) for s, ln, lv in runs(t.rec_host, end) if lv]
    tgt = [(s, ln) for s, ln, lv in runs(t.rec_tgt, end) if lv]
    for (s, ln) in host:
        for (ts, tl) in tgt:
            if s < ts + tl and ts < s + ln:
                errs.append(f"host pulls during target pulse at {ts}")
    if len(host) < 9:
        return ["no entry"]
    ok = lambda v, c: abs(v - c) <= 0.05 * c   # noqa: E731
    if host[0][1] < 800:
        errs.append(f"entry low {host[0][1]}")
    ends = [s + ln for s, ln in host]
    for i in range(1, 9):
        half = 25000 if i <= 4 else 12500
        hi = host[i][0] - ends[i - 1]
        if not ok(hi, half) or not ok(host[i][1], half):
            errs.append(f"entry pulse {i}: high {hi} low {host[i][1]}")
    sync = tgt[0]
    if not (sync[0] > ends[8]):
        errs.append("sync before entry end")
    tacks = tgt[1:]
    frames_bits = []
    cur = []
    hi_after = []
    k = 9
    ai = 0
    prev_ack_fall = None
    first = True
    for i in range(9, len(host)):
        s, ln = host[i]
        if first:
            if s - (sync[0] + sync[1]) < 12:
                errs.append(f"first frame {s - (sync[0] + sync[1])} after sync end")
            first = False
        if not cur and prev_ack_fall is not None and s - prev_ack_fall < 131:
            errs.append(f"frame at {s}: {s - prev_ack_fall} after ack fall")
        if 119 <= ln <= 131:
            bit = 0
        elif 12 <= ln <= 13:
            bit = 1
        else:
            errs.append(f"bad low {ln} at {s}")
            bit = 1 if ln < 69 else 0
        cur.append((bit, s, ln))
        # end of frame? next target pulse comes before next host low
        nxt = host[i + 1][0] if i + 1 < len(host) else end
        if ai < len(tacks) and tacks[ai][0] < nxt:
            a0, al = tacks[ai]
            ai += 1
            if al != 12:
                errs.append(f"NACK at {a0}")
            prev_ack_fall = a0
            frames_bits.append(cur)
            cur = []
        else:
            hi = nxt - (s + ln)
            want = (12, 13) if bit == 0 else (119, 131)
            if not want[0] <= hi <= want[1]:
                errs.append(f"bad high {hi} after bit {bit} at {s}")
    if cur:
        errs.append(f"unterminated frame {cur}")
    if ai != len(tacks):
        errs.append("extra target pulses")
    # decode
    got = []
    vals = []
    for fb in frames_bits:
        b = [x for x, _, _ in fb]
        d = b[1:-1]
        p = 0
        for x in d:
            p ^= x
        if b[0] != 0 or b[-1] != p:
            errs.append(f"frame start/parity wrong at {fb[0][1]}")
        v = 0
        for x in d:
            v = v << 1 | x
        vals.append((len(d), v))
    i = 0
    while i < len(vals):
        if vals[i] != (3, 2):
            errs.append(f"expected WOTF cmd, got {vals[i]}")
            break
        if i + 4 >= len(vals):
            errs.append("truncated")
            break
        nb = vals[i + 1][1]
        if any(L != 8 for L, _ in vals[i + 1:i + 5 + nb]):
            errs.append("bad frame length")
        ad = vals[i + 2][1] << 16 | vals[i + 3][1] << 8 | vals[i + 4][1]
        data = [v for _, v in vals[i + 5:i + 5 + nb]]
        got.append({"addr": ad, "data": data})
        i += 5 + nb
    want = [{"addr": m["addr"], "data": list(m["data"])} for m in msgs]
    if got != want:
        errs.append(f"decoded {len(got)} msgs != sent {len(want)}")
        for g, w in zip(got, want):
            if g != w:
                errs.append(f"  first diff: got {g} want {w}")
                break
    # report some timing stats
    lows = sorted({ln for _, ln in host[9:]})
    gaps = [host[i][0] - prev for i, prev in []]
    return errs, {"frames": len(frames_bits), "low lengths": lows, "msgs": len(got),
                  "nacks": t.nack, "sync->first": host[9][0] - sync[0] - sync[1]}


class H:
    MAX_CLOCKS = 200_000_000
    TAIL_CLOCKS = 1000

    def payload_bits(self, msg):
        return 24 + 8 * len(msg["data"])


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    rng = random.Random(seed)
    msgs = []
    for _ in range(count):
        n = rng.choice([1, 2, 3, 4, 5, 8, 16, rng.randrange(1, 256)])
        msgs.append({"addr": rng.randrange(1 << 24), "data": [rng.randrange(256) for _ in range(n)]})
    if seed == 0:
        msgs = [{"addr": 0x007F80, "data": [0xA0, 0x01]}, {"addr": 0xFFFFFF, "data": [0xFF] * 3},
                {"addr": 0, "data": [0]}, {"addr": 0x123456, "data": list(range(255))}]
    A = blindkit.load(os.path.join(HERE, "handin.py"), "handin")
    b = petribench.Bench("feat-safe")
    t = b.gpio(Target(b))
    problems, log = asyncio.run(blindkit.run(b, H(), A, msgs))
    print("host:", problems or "OK", [(p, u, l) for p, u, l in log][:3], "...")
    over = [x for x in log if x[2] is not None and x[1] > x[2]]
    errs, info = check(t, msgs, t.n)
    print(info)
    print("ERRORS:" if errs else "waveform OK", *errs[:20], sep="\n  ")
    print("faults/status: 0x%04x" % (b.core.state()[4] if hasattr(b.core, "state") else 0))
    return 1 if (errs or problems or over) else 0


if __name__ == "__main__":
    sys.exit(main())
