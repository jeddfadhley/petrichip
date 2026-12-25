"""Scratch check (not used by handin.py).

A: the coder net on the bare model with an ideal host that tops up D0 the
   moment there is room (writes land on the next clock, which no SPI host can
   do). Checks the FlexRay coding of the net against TASK.md with fr_tools.
B: the same net behind the real SPI bench: the shortest frame (no data)
   cannot be fed in time.
Run from the repository root:  python3 handin/flexray/demo_coder.py
"""
import asyncio
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "sw"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "kit"))
sys.path.insert(0, HERE)
from petri import Model, asm, regmap, PRESETS           # noqa: E402
from petri.pncheck import check_text                    # noqa: E402
import fr_tools as T                                    # noqa: E402

cfg = PRESETS["feat-safe"]
rm = regmap(cfg)
TEXT = open(os.path.join(HERE, "flexray_coder.pn")).read()


def rand_msg(rng, dyn, L):
    if dyn:
        return dict(id=rng.randrange(1024, 2048), cycle=rng.randrange(64), ppi=rng.randrange(2),
                    nfi=1, sync=0, startup=0, dynamic=1,
                    data=[rng.randrange(256) for _ in range(L)])
    nfi = rng.randrange(2)
    return dict(id=rng.randrange(1, 1024), cycle=rng.randrange(64), ppi=rng.randrange(2),
                nfi=nfi, sync=rng.randrange(2), startup=rng.randrange(2), dynamic=0,
                data=[rng.randrange(256) if nfi else 0 for _ in range(L)])


def demo_a(msgs):
    a = asm.assemble_full(TEXT, cfg)
    m = Model(cfg)
    m.load(a.words)
    fifo0, fifo1 = rm["CHAN"] + 1, rm["CHAN"] + 3
    edges, clk = [(0, 1)], 0
    for _ in range(80):                         # >= 11 idle bits before the first TSS
        m.step(0); clk += 1
    for msg in msgs:
        q = T.wire_bytes(msg)
        while q and len(m.chans[0].tx) < 4:      # pre-fill D0, then the control byte
            m.reg_write(fifo0, q.pop(0)); m.step(0); clk += 1
        m.reg_write(fifo1, 0x80 if msg["dynamic"] else 0)
        while True:
            r = m.step(0); clk += 1
            lv = r.pins_out >> 8 & 1
            if lv != edges[-1][1]:
                edges.append((clk, lv))
            if q and len(r.channels[0][1]) < 4:
                m.reg_write(fifo0, q.pop(0))
            if not q and a.place_names(r.marking) == ["fr.IDLE"] and not r.channels[1][1]:
                break
        assert r.faults == 0, r.faults
    for _ in range(200):
        r = m.step(0); clk += 1
    frames, probs = T.decode(edges)
    print("A: ideal host:", probs or "line high at start")
    return T.check(frames, msgs)


async def demo_b():
    import petribench
    b = petribench.Bench("feat-safe")
    await b.reset(start_high=True)

    class Rec:
        def __init__(self):
            self.edges, self.n = [(0, 1)], 0

        def step(self, w):
            self.step_n(w, 1)

        def step_n(self, w, k):
            lv = w >> 8 & 1
            if lv != self.edges[-1][1]:
                self.edges.append((self.n, lv))
            self.n += k
    rec = b.monitor(Rec())
    await b.load(TEXT)
    await b.run(200)
    msg = dict(id=5, cycle=3, ppi=0, nfi=1, sync=1, startup=1, dynamic=0, data=[])
    q = T.wire_bytes(msg)
    for v in q[:4]:
        await b.push(0, v)
    t0 = b.cycles
    await b.push(1, 0)                           # control byte: frame starts
    late = []
    for v in q[4:]:
        await b.push(0, v)
    await b.run(2000)
    frames, _ = T.decode(rec.edges)
    print("B: decoded on the wire:", [(f["bytes"], f["err"]) for f in frames],
          "expected", q)
    print(f"B: SPI host: {len(q)} wire bytes; one push takes about "
          f"{(b.cycles - t0 - 2000) // (len(q) - 3)} clocks, the wire uses 50 per byte")


def main():
    rep = check_text(TEXT, cfg)
    print(rep.text())
    rng = random.Random(7)
    msgs = [rand_msg(rng, d, L) for d, L in
            [(0, 0), (1, 2), (0, 8), (1, 30), (0, 254), (1, 254), (1, 0), (0, 16)]]
    ok = demo_a(msgs)
    print("A:", "all frames OK" if ok else "FAILED")
    asyncio.run(demo_b())


if __name__ == "__main__":
    main()
