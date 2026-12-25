"""Prove the fast core equal to the plain model, pin for pin and register for
register.

    python3 blind/judge/prove_fast.py [--nets N] [--clocks N] [--seed S] [--presets a,b]

Two chips get the same pads on every clock: PlainCore (sw/petri/model.py
behind a Python SPI slave) and FastCore (petricore.c, with its idle skip on).
Random nets, random pin activity (bursts and long quiet stretches), random
host traffic over SPI: FIFO pushes and pops, register reads, MARK, TOKEN_SET,
TOKEN_CLR, CTRL with single steps and halt-on-fault, counters, pins,
breakpoints, and row writes while running. After every stretch of constant
pads the output pads, the stretch length and all state must be equal:
marking, FIRED, pins, faults, RUN, FAULT_INFO, ages, counters, channels.
Then the library nets (nets/*.pn, nets/demos/*.pn), the same way.
Every other net runs after reset(start_high=True).
Any difference is printed and gives exit status 1.

--against rtl compares the fast core with the generated Verilog instead
(output pads and MISO on every clock; the RTL's state is not read out).
"""
import argparse
import asyncio
import glob
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "..", "kit"))
import petribench as P                                         # noqa: E402
from petri import asm                                          # noqa: E402
from petri.config import image_layout, row_fields              # noqa: E402


class Different(AssertionError):
    pass


class PairCore:
    name = "pair"

    def __init__(self, cfg):
        self.a, self.b = P.PlainCore(cfg), P.FastCore(cfg)
        self.clocks = 0

    def reset(self, start_high=False):
        self.a.reset(start_high)
        self.b.reset(start_high)
        if self.a.out() != self.b.out():
            raise Different(f"after reset: plain {self.a.out():#x}, fast {self.b.out():#x}")

    def run(self, ui, uio, n):
        ka, oa = self.a.run(ui, uio, n)
        kb, ob = self.b.run(ui, uio, n)
        self.clocks += ka
        if (ka, oa) != (kb, ob):
            raise Different(f"clock {self.clocks}: plain {ka} {oa:#x}, fast {kb} {ob:#x}")
        sa, sb = self.a.state(), self.b.state()
        if sa != sb:
            d = [(i, x, y) for i, (x, y) in enumerate(zip(sa, sb)) if x != y]
            raise Different(f"clock {self.clocks}: state (index, plain, fast) {d[:6]}")
        return ka, oa


class Fidget:
    """Random levels on some of pins 0-7 and ui_in, with quiet stretches."""

    def __init__(self, rng):
        self.rng = rng

    def shake(self, bench):
        r = self.rng
        bench.dev_low = r.randrange(256) if r.random() < .7 else 0
        bench.ui_drive = r.randrange(256)


def random_image(rng, cfg):
    f, lay, W = row_fields(cfg), image_layout(cfg), cfg.row_words
    words = [0] * lay["_end"]
    np = rng.randint(3, min(cfg.places, 12))
    place = lambda: rng.randrange(np)                          # noqa: E731
    dense = rng.random()
    for i in range(cfg.rows):
        if rng.random() > dense:
            continue
        v = 0

        def put(name, x):
            nonlocal v
            v |= (x & ((1 << f[name][1]) - 1)) << f[name][0]
        put("IN", sum(1 << p for p in {place() for _ in range(rng.choice((1, 1, 1, 2, 3)))}))
        put("OUT", sum(1 << p for p in {place() for _ in range(rng.choice((0, 1, 1, 1, 2)))}))
        for t in (0, 1):
            if rng.random() < .15:
                put(f"T{t}_IDX", place()), put(f"T{t}_VALID", 1), put(f"T{t}_POL", rng.randrange(2))
            if rng.random() < .15:
                put(f"PG{t}_PIN", rng.randrange(16)), put(f"PG{t}_MODE", rng.randrange(1, 6))
            if rng.random() < .35:
                put(f"PA{t}_PIN", rng.randrange(16)), put(f"PA{t}_MODE", rng.randrange(1, 8))
        if rng.random() < .25:
            put("CG_CTR", rng.randrange(cfg.counters)), put("CG_MODE", rng.randrange(1, 4))
        if rng.random() < .15:
            put("DG_MODE", rng.randrange(1, 4))
        if rng.random() < .35:
            put("CA_CTR", rng.randrange(cfg.counters)), put("CA_MODE", rng.randrange(1, 4))
        put("DA_CHAN", rng.randrange(cfg.channels))
        if rng.random() < .35:
            put("DA_MODE", rng.randrange(1, 4))
        put("DELAY", rng.choice((0, 0, 1, 2, 5, rng.randrange(40), rng.randrange(400), rng.randrange(5000))))
        words[lay["ROWS"] + i * W: lay["ROWS"] + (i + 1) * W] = [v >> 16 * k & 0xFFFF for k in range(W)]
    m = sum(1 << p for p in range(np) if rng.random() < .5)
    for k in range(cfg.mark_words):
        words[lay["MARK"] + k] = m >> 16 * k & 0xFFFF
    for k in range(cfg.counters):
        words[lay["RELOAD"] + k] = rng.choice((0, 1, 3, 8, 255))
    for k in range(cfg.channels):
        words[lay["CHAN_CFG"] + k] = rng.randrange(64)
    words[lay["PIN_OUT"]], words[lay["PIN_OE"]] = rng.randrange(1 << 16), rng.randrange(1 << 16)
    return words


async def traffic(b, rng, clocks, wild):
    """Random pads and host accesses until `clocks` clocks have passed."""
    rm, cfg, fid = b.rm, b.cfg, Fidget(rng)
    n_regs = rm["_end"]
    end = b.cycles + clocks
    while b.cycles < end:
        x = rng.random()
        fid.shake(b)
        if x < .55:
            await b.run(rng.choice((1, 2, 3, 5, 9, 14, 30, 200, 3000)))
        elif x < .72:
            await b.push(rng.randrange(cfg.channels), rng.randrange(256))
        elif x < .82:
            await b.read_burst(rng.choice((rng.randrange(1, n_regs), rng.randrange(128))), rng.randint(1, 3))
        elif x < .88:
            await b.pop(rng.randrange(cfg.channels))
        elif x < .90:
            await b.write(rm["COUNTER"] + rng.randrange(cfg.counters), rng.randrange(256))
        elif wild:
            name = rng.choice(("CTRL", "CTRL", "MARK", "TOKEN_SET", "TOKEN_CLR", "PIN_OUT",
                               "PIN_OE", "CHAN", "ROW", "BP_PLACE", "BP_ROW"))
            if name == "CTRL":
                await b.write(rm["CTRL"], rng.choice((1, 1, 1, 1, 5, 9, 2, 0, 13)))
            elif name == "CHAN":
                await b.write(rm["CHAN"] + 2 * rng.randrange(cfg.channels), rng.randrange(64))
            elif name == "ROW":
                await b.write(rm["ROW_SEL"], rng.randrange(cfg.rows))
                await b.write_burst(rm["ROW_DATA"], [rng.choice((0, rng.randrange(1 << 16)))
                                                     for _ in range(rng.randint(1, 3))])
            elif name in rm:
                v = rng.randrange(16) if name.startswith("BP") else rng.randrange(1 << 12)
                await b.write(rm[name], v)
    if wild and rng.random() < .3:
        await b.write(rm["CTRL"], 1)


class RtlPair:
    """rtlcore.LockstepCore, raising at the first difference."""
    name = "rtl pair"

    def __init__(self, cfg):
        from rtlcore import LockstepCore
        self.lock = LockstepCore(cfg)
        self.b, self.clocks = self.lock.model, 0

    def reset(self, start_high=False):
        self.lock.reset(start_high)

    def run(self, ui, uio, n):
        r = self.lock.run(ui, uio, n)
        self.clocks = self.lock.compared
        if self.lock.mismatch:
            raise Different(f"clock {self.lock.mismatch[0]}: {self.lock.mismatch[1]}")
        return r


async def one(cfg, words, rng, clocks, wild, pair, start_high):
    core = pair(cfg)
    b = P.Bench(cfg.name, core=core)
    await b.reset(start_high=start_high)
    for addr, ws in asm.image_writes(words, cfg):
        await b.write_burst(addr, ws)
    await b.write(b.rm["CTRL"], rng.choice((1, 1, 1, 5)) if wild else 1)
    await traffic(b, rng, clocks, wild)
    return core



def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nets", type=int, default=100)
    ap.add_argument("--clocks", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--presets", default="feat-safe,feat-lean,feat,spec")
    ap.add_argument("--against", choices=("plain", "rtl"), default="plain")
    a = ap.parse_args()
    pair = PairCore if a.against == "plain" else RtlPair
    t0, total, stepped, skipped, bad = time.time(), 0, 0, 0, 0
    for name in a.presets.split(","):
        cfg = P.PRESETS[name]
        jobs = [(f"random {k}", None) for k in range(a.nets)]
        for p in sorted(glob.glob(os.path.join(ROOT, "nets", "*.pn"))
                        + glob.glob(os.path.join(ROOT, "nets", "demos", "*.pn"))):
            try:
                jobs.append((os.path.relpath(p, ROOT), asm.assemble(open(p).read(), cfg)))
            except asm.AsmError:
                continue                                       # does not fit this preset
        n_lib = len(jobs) - a.nets
        clocks = 0
        for i, (label, words) in enumerate(jobs):
            rng = random.Random(f"{a.seed}:{name}:{label}")
            wild = words is None
            try:
                core = asyncio.run(one(cfg, words or random_image(rng, cfg), rng, a.clocks, wild,
                                       pair, bool(i % 2)))
            except Different as e:
                print(f"DIFFERENT {name} {label}: {e}")
                bad += 1
                continue
            clocks += core.clocks
            s, k = core.b.counts()
            stepped, skipped = stepped + s, skipped + k
        total += clocks
        print(f"{name}: {a.nets} random nets and {n_lib} library nets, {clocks} clocks: "
              f"{'equal' if not bad else 'DIFFERENT'}", flush=True)
    print(f"{total} clocks compared with {a.against}, {skipped} of them skipped by the fast core, "
          f"{time.time() - t0:.0f} s; {bad} differences")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
