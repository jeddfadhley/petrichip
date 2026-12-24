"""Job 3a on half an RP2350. Written by a reviewer after the first result.

Six lines stay on six state machines (WATCH1 in job3.py). The other six go to
ONE core running watch6i.s, which reads the GPIO edge latches (IO_BANK0 INTR1)
instead of the levels, so a 40 ns pulse is not missed. Stimulus as in job3.py.

What is modelled, and how (E = a reading of the datasheet, not measured):
  * edge latch: two-flop synchroniser, one more clock to latch (E)
  * INTR1 read 4 cycles, write 5: a load or store is 2, and the APB bridge takes
    "a minimum of three cycles for a read, and four cycles for a write"
    (datasheet 2.1.4); the whole bridge time less one is added (E)
  * a read returns the latch as it was when the load started; the clear lands
    when the store ends, and wins over a new edge (worst case)
  * the core is the Cortex-M0+ model in thumb.py; the RP2350 has M33 cores

    python3 job3_hybrid.py [trials]     campaigns and sweeps
    python3 job3_hybrid.py worst        the constructed worst case
    python3 job3_hybrid.py early        the sweep for early alarms

H2H_RD, H2H_WR and H2H_MARGIN change the bus costs and the safety margin."""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import job3  # noqa: E402
import thumb  # noqa: E402

INTR1 = 0x40028234
RD = int(os.environ.get("H2H_RD", 4))   # cycles for a load through the APB bridge
WR = int(os.environ.get("H2H_WR", 5))   # cycles for a store through it
PASS = RD + WR + 2 + 6 * 5 + 2         # cycles in one pass of watch6i.s
MARGIN = int(os.environ.get("H2H_MARGIN", 8))   # cycles: see never_early() below
_BUILT = {}


class Core(thumb.Core):
    """thumb.Core plus the latched edge bits of GPIO 8-15."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.latch = self.pend = 0
        self.prev = None
        self.clears = []           # (clock, mask)
        self.reads = []            # clocks at which INTR1 was sampled

    def step(self, pins):
        self.latch |= self.pend                       # edges of the clock before
        if self.prev is None:
            self.prev = pins
        chg, self.pend = pins ^ self.prev, 0
        for i in range(8):
            if chg >> i & 1:
                self.pend |= (8 if pins >> i & 1 else 4) << 4 * i
        self.prev = pins
        while self.clears and self.clears[0][0] <= self.t:
            self.latch &= ~self.clears.pop(0)[1]      # the clear wins over an edge of the same clock
        super().step(pins)

    def rd(self, a, n=4):
        if a == INTR1:
            self.reads.append(self.t)
            return self.latch, RD
        return super().rd(a, n)

    def wr(self, a, v, n=4):
        if a == INTR1:
            self.clears.append((self.t + WR - 1, v & 0xCCCCCCCC))
            return WR
        return super().wr(a, v, n)


def build():
    if not _BUILT:
        _BUILT["x"] = thumb.build("watch6i.s")
    return _BUILT["x"]


def reloads(lim, per):
    """Passes to count for each of lines 6-11: N * PASS >= limit + MARGIN."""
    return [-(-(int(x / per) + 1 + MARGIN) // PASS) for x in lim[6:12]]


def core6(lim, ch, end, mhz=150, margin=None):
    code, sym = build()
    per = 1000 / mhz
    c = Core(code, sym["watch6i"], (0x20000000,))
    for i, n in enumerate(reloads(lim, per)):
        c.ram[4 * i:4 * i + 4] = n.to_bytes(4, "little")
    lv = job3.levels(ch, per, int(end / per))
    s1 = s2 = lv[0] >> 6 & 63
    for k, w in enumerate(lv):
        c.step(s2)
        s2, s1 = s1, w >> 6 & 63
        if c.out:
            for _ in range(24):
                c.step(s2)
            return (k + 1) * per, [6 + c.r[1]]
    return None, []


def hybrid(lim, ch, end, mhz=150):
    a = job3.pio_12(lim, ch, end, mhz, lines=range(6))
    b = core6(lim, ch, end, mhz)
    hit = [x for x in (a, b) if x[0] is not None]
    return min(hit, key=lambda x: x[0]) if hit else (None, [])


def pass_is_constant(mhz=150):
    """Every pass of the loop is PASS cycles, edges or not."""
    rng = random.Random(1)
    tr = job3.trial(rng)
    code, sym = build()
    per = 1000 / mhz
    c = Core(code, sym["watch6i"], (0x20000000,))
    for i in range(6):
        c.ram[4 * i:4 * i + 4] = (10 ** 6).to_bytes(4, "little")
    lv = job3.levels(tr[1], per, 20000)
    s1 = s2 = lv[0] >> 6 & 63
    for w in lv:
        c.step(s2)
        s2, s1 = s1, w >> 6 & 63
    gaps = {b - a for a, b in zip(c.reads[1:], c.reads[2:])}
    assert gaps == {PASS}, gaps
    return PASS


def never_early(mhz=150, steps=range(1400)):
    """A line whose gaps are just under its limit must never raise ALARM, at
    any phase, with 40 ns pulses on it and on its neighbours. The limit is
    chosen so that the pass count has no rounding to spare: N * PASS is
    exactly limit + 1 + MARGIN cycles. (With H2H_MARGIN=-1 this sweep fails,
    which shows it can catch an early alarm.)"""
    per = 1000 / mhz
    cyc = 70 * PASS - 1 - MARGIN
    lim_ns = (cyc + 0.999) * per
    assert reloads([lim_ns] * 12, per) == [70] * 6
    lim = [lim_ns] * 12
    n = 0
    for step in steps:
        g = lim_ns - 0.01 - (step * 0.35) % 13        # the gap: 0.01 to 13 ns under the limit
        for style in (0, 1, 2):
            t, ch = 500.0 + step * 0.37, [[] for _ in range(12)]
            while t < 5 * lim_ns:
                ch[8].append(t)
                if style == 1:                        # a 40 ns pulse: two changes
                    ch[8].append(t + 40)
                t += g
            for i in (6, 7, 9, 10, 11):               # busy neighbours, some with pulses
                u = 300.0 + 53 * i
                while u < 6 * lim_ns:
                    ch[i].append(u)
                    if style == 2:
                        ch[i].append(u + 40)
                    u += 937 + 61 * i
            end = ch[8][-1] + g - 1                   # stop looking just before the limit can have passed
            got = core6(lim, ch, end, mhz)
            assert got[0] is None, (step, style, got, ch[8][-1])
            n += 1
    return n


def lateness(mhz=150, lim_ns=20000, n=4000):
    """Worst and best lateness of the core part alone over a phase sweep."""
    per = 1000 / mhz
    lo, hi = 1e9, 0
    for k in range(n):
        lim = [lim_ns + 20 * (k % 97)] * 12
        stop = 3000 + k * 1.7133
        ch = [[] for _ in range(12)]
        ch[6 + k % 6] = [100.0, stop]
        for i in range(6, 12):
            if i != 6 + k % 6:
                u = 200.0 + 31 * i
                while u < stop + lim[0] + 3000:
                    ch[i].append(u)
                    u += 400 + 7 * i + (k % 5) * 100
        t, who = core6(lim, ch, stop + lim[0] + 3000, mhz)
        assert who == [6 + k % 6], (k, t, who)
        late = t - stop - lim[0]
        assert late >= 0, (k, late)
        lo, hi = min(lo, late), max(hi, late)
    return lo, hi


def worst_case(mhz=150):
    """The slowest case by construction: the line served last, a limit that
    leaves the most rounding, and the last change swept over one pass in
    steps of a quarter cycle. Constant passes make this the model's maximum."""
    per = 1000 / mhz
    worst = 0
    for extra in range(PASS):                         # find the limit with the most rounding
        cyc = 3000 + extra
        lim_ns = cyc * per - 0.01
        n = -(-(int(lim_ns / per) + 1 + MARGIN) // PASS)
        slack = n * PASS - cyc
        if slack == PASS + MARGIN - 1 or extra == PASS - 1:
            break
    for q in range(4 * PASS + 8):
        stop = 4000 + q * per / 4
        lim = [lim_ns] * 12
        ch = [[100.0, 150.0 + 40 * i] for i in range(12)]
        ch[11] = [100.0, stop]
        for i in range(6, 11):
            u = 300.0
            while u < stop + lim_ns + 3000:
                ch[i].append(u)
                u += 700 + 13 * i
        t, who = core6(lim, ch, stop + lim_ns + 3000, mhz)
        assert who == [11], who
        worst = max(worst, t - stop - lim_ns)
    return worst, slack


if __name__ == "__main__":
    if sys.argv[1:] == ["early"]:                     # does the never-early sweep have teeth?
        try:
            print(f"margin {MARGIN} cycles: never early in", never_early(), "runs")
        except AssertionError as e:
            print(f"margin {MARGIN} cycles: EARLY ALARM caught by the sweep:", str(e)[:80])
        sys.exit()
    if sys.argv[1:] == ["worst"]:                     # only the constructed worst case
        print(f"read {RD}, write {WR} cycles, pass {pass_is_constant()}: worst case at 150 MHz %.1f ns (rounding %d cycles)" % worst_case(150))
        sys.exit()
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    show = lambda name, r: print(f"{name:58s} late {r[0]:.1f} .. {r[1]:.1f} ns, wrong {r[2]}/{r[3]}")  # noqa: E731
    print("pass of watch6i.s:", pass_is_constant(), "cycles, constant")
    rng = random.Random(3)                            # the seed and generator of job3.py
    fast = [job3.trial(rng, simultaneous=k % 2) for k in range(n)]
    for mhz in (150, 133):
        show(f"6 machines + 1 core, {mhz} MHz, levels >= 40 ns", job3.campaign(lambda *a: hybrid(*a, mhz), fast))
    for seed in (11, 12, 13):
        rng = random.Random(seed)
        more = [job3.trial(rng, simultaneous=k % 2) for k in range(n)]
        show(f"  the same, seed {seed}", job3.campaign(hybrid, more))
    rng = random.Random(21)
    wide = [job3.trial(rng, lo=20000, hi=1000000, simultaneous=k % 2) for k in range(max(4, n // 10))]
    show("  limits 20 us .. 1 ms", job3.campaign(hybrid, wide))
    only = [t for t in fast if t[2] >= 6]
    show("core part alone (victim on lines 6-11)", job3.campaign(core6, only))
    print("phase sweep, core part alone: late %.1f .. %.1f ns" % lateness())
    for mhz in (150, 133):
        print(f"worst case by construction, {mhz} MHz: %.1f ns late (rounding %d cycles)" % worst_case(mhz))
    print("never early:", never_early(), "runs with gaps just under the limit, no ALARM")
