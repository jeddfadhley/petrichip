"""Job 3: a watchdog on 12 lines. The same stimulus, in ns, for every machine.

A trial: 12 random waveforms; one victim line stops changing at a known time.
Late = (ALARM pad rises) - (the victim's last change) - (its limit).
Every other line keeps changing, with gaps up to just under its own limit."""
import os
import random
import sys
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "sw")]
from gen_watch12 import net  # noqa: E402
from petri import Model, asm  # noqa: E402
from petri.config import PRESETS  # noqa: E402
from pio import Pio, Sm, assemble  # noqa: E402

N = 12
CFG = PRESETS["feat-safe"]

WATCH1 = """
; One line, one machine. OSR holds the limit in passes of 2 cycles.
; JMP PIN is the line; SET pin 0 is ALARM; flag `rel` tells which line.
low:
    mov x, osr
low1:
    jmp pin high
    jmp x-- low1
    jmp dead
high:
    mov x, osr
high1:
    jmp pin high2
    jmp low
high2:
    jmp x-- high1
dead:
    set pins, 1
    irq set 0 rel
stay:
    jmp stay
"""


def trial(rng, lo=20000, hi=60000, min_gap=40, simultaneous=False):
    """(limits ns, change times ns per line, victim, its last change)."""
    lim = [rng.randrange(lo, hi, 20) for _ in range(N)]
    v = rng.randrange(N)
    stop = rng.randrange(lo, 2 * hi) + rng.random()
    end = stop + lim[v] + 5000
    ch = []
    for i in range(N):
        t, c = float(rng.randrange(0, 2000)), []
        style = rng.random()
        while t < (stop if i == v else end):
            c.append(t)
            t += min_gap + rng.random() * (lim[i] - min_gap - 200) * (1 if rng.random() < style else 0.02)
        ch.append(c)
    ch[v].append(stop) if stop - ch[v][-1] >= min_gap else ch[v].__setitem__(-1, stop)
    if simultaneous:                      # every other line changes as the victim expires
        at = stop + lim[v] + rng.randrange(-100, 200)
        for i in range(N):
            if i != v:
                k = [c for c in ch[i] if c < at - min_gap] + [at]
                k += [c for c in ch[i] if c > at + min_gap]
                ch[i] = k
                for a, b in zip(k, k[1:] + [end]):
                    if b - a > lim[i] - 150:
                        lim[i] = (int(b - a) + 400) // 20 * 20
    return lim, ch, v, stop


def levels(ch, period, n):
    """Raw input word for each clock: bit i is line i at time clock*period."""
    d = [0] * (n + 2)
    p = float(period)
    for i, c in enumerate(ch):
        for t in c:
            k = int(t / p) + 1            # first edge after the change
            if k < n:
                d[k] ^= 1 << i
    w, out = 0, []
    for x in d[:n]:
        w ^= x
        out.append(w)
    return out


def chip(lim, ch, end, model=Model):
    text = net([-(-x // 20) for x in lim])
    m = model(CFG)
    a = asm.assemble_full(text, CFG)
    m.load(a.words)
    # The chip runs its reset levels before the first change; same for all machines.
    for k, w in enumerate(levels(ch, 20, int(end / 20))):
        r = m.step(w)
        if r.pins_out >> 13 & 1:
            m.step(w)
            dead = [i for i in range(N) if a.symbols["places"].index(f"D{i}") in
                    [b for b in range(32) if m.marking >> b & 1]]
            assert not m.faults
            return (k + 1) * 20, dead
    return None, []


def pio_12(lim, ch, end, mhz=150, lines=range(N)):
    """RP2350: a state machine for each line. 3 blocks, so 3 ALARM pads, wired
    together outside (open drain) or joined by a core."""
    per = F(1000, mhz)
    prog = assemble(WATCH1)
    blocks = []
    for j, i in enumerate(lines):
        if j % 4 == 0:
            blocks.append([])
        # 1 pass = 2 cycles; one more pass so a change is never judged early
        blocks[-1].append(Sm(prog, n=j % 4, jmp_pin=i, set_=(13, 1), osr=-(-lim[i] // (2 * per)) - 1))
    p = Pio(blocks)
    for k, w in enumerate(levels(ch, per, int(end / per))):
        p.step(w)
        if any(p.out):
            p.step(w)
            return float((k + 1) * per), [4 * b + f for b in range(len(blocks)) for f in range(4) if p.irq[b] >> f & 1]
    return None, []


def core_12(lim, ch, end, mhz):
    """One core runs watch12() from cores.c. No state machines."""
    import thumb
    code, sym = thumb.build("cores.c")
    per = 1000 / mhz
    c = thumb.Core(code, sym["watch12"], (0x20000000, 0x20000040, 1 << 13, 0x20000080))
    for i, x in enumerate(lim):
        # 6 cycles: the two flops, and IN is read before the time
        c.ram[4 * i:4 * i + 4] = ((int(x / per) + 1 + 6) << 8).to_bytes(4, "little")
    return _run(c, ch, end, per, lambda: [c.ram[0x80]])


def core_6(lim, ch, end, mhz):
    """One core runs watch6() on lines 6-11; machines would take the rest."""
    import thumb
    code, sym = thumb.build("cores.c")
    per = 1000 / mhz
    c = thumb.Core(code, sym["watch6"], (0x20000000, 0x20000040, 1 << 13, 0x20000080))
    for i in range(6):
        c.ram[4 * i:4 * i + 4] = ((int(lim[6 + i] / per) + 7) << 8).to_bytes(4, "little")
    return _run(c, ch, end, per, lambda: [6 + c.ram[0x80]])


def core_2(lim, ch, end, mhz, a=8):
    """One core runs watch2.s on lines a and a+1."""
    import thumb
    code, sym = thumb.build("watch2.s", f"-Wa,-defsym,PIN_A={a}")
    per = 1000 / mhz
    n = [int((lim[i] / per + 2) / 13.25) + 1 for i in (a, a + 1)]
    c = thumb.Core(code, 0, (thumb.SIO, n[0], n[1], 1 << 13))
    return _run(c, ch, end, per, lambda: [a if c.r[2] >> 31 else a + 1])


def _run(c, ch, end, per, who):
    lv = levels(ch, per, int(end / per))
    s1 = s2 = lv[0]
    for k, w in enumerate(lv):
        c.step(s2)
        s2, s1 = s1, w
        if c.out:
            for _ in range(20):
                c.step(s2)
            return (k + 1) * per, who()
    return None, []


def judge(res, tr):
    """ns late, or None for a wrong result."""
    t, who = res
    lim, ch, v, stop = tr
    if t is None or v not in who:
        return None
    return t - stop - lim[v]


def campaign(run, trials):
    late, bad = [], 0
    for tr in trials:
        end = tr[3] + tr[0][tr[2]] + 5000
        x = judge(run(tr[0], tr[1], end), tr)
        if x is None or x < 0:
            bad += 1
        else:
            late.append(x)
    return min(late, default=None), max(late, default=None), bad, len(trials)


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    rng = random.Random(3)
    fast = [trial(rng, simultaneous=k % 2) for k in range(n)]
    slow = [trial(rng, min_gap=2000, simultaneous=k % 2) for k in range(n)]
    show = lambda name, r: print(f"{name:52s} late {r[0]} .. {r[1]} ns, wrong {r[2]}/{r[3]}")  # noqa: E731
    show("chip, 50 MHz", campaign(chip, fast))
    show("RP2350, 12 machines, 150 MHz", campaign(pio_12, fast))
    for mhz in (133, 150, 200):
        show(f"one core, 12 lines, {mhz} MHz, levels >= 2 us", campaign(lambda *a: core_12(*a, mhz), slow))
    show("one core, 12 lines, 200 MHz, levels >= 40 ns", campaign(lambda *a: core_12(*a, 200), fast))
    six = []
    while len(six) < n:
        t = trial(rng, simultaneous=len(six) % 2, min_gap=1000)
        if t[2] >= 6:
            six.append(t)
    for mhz in (133, 150, 200):
        show(f"one core, 6 lines, {mhz} MHz, levels >= 1 us", campaign(lambda *a: core_6(*a, mhz), six))
    two = []
    while len(two) < n:
        t = trial(rng, simultaneous=len(two) % 2, min_gap=200)
        if t[2] in (8, 9):
            two.append(t)
    for mhz in (133, 200):
        show(f"one core, 2 lines, {mhz} MHz, levels >= 200 ns", campaign(lambda *a: core_2(*a, mhz), two))
