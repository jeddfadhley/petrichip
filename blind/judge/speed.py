"""Clocks per second of each core on three made-up nets.

    python3 blind/judge/speed.py [preset]
"""
import asyncio
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "kit"))
sys.path.insert(0, HERE)
import petribench as P                                         # noqa: E402
from rtlcore import LockstepCore, RtlCore                      # noqa: E402

NETS = {
    "slow blink (an edge every 1000 clocks)": "place A*\npin L = 8 low\nA -> A after 999 do L toggle\n",
    "fast blink (an edge every 4 clocks)": "place A*\npin L = 8 low\nA -> A after 3 do L toggle\n",
    "busy (rows fire on every clock, slow pin)":
        "place A* B*\npin L = 8 low\ncounter c = 0 reload 0\nA -> A do inc c\nB -> B after 999 do L toggle\n",
}


class Dev:
    def step(self, wires):
        return 0


async def rate(core, net, clocks, dev=False):
    b = P.Bench(core.cfg.name if hasattr(core, "cfg") else None, core=core)
    await b.load(net)
    if dev:
        b.gpio(Dev())
    t = time.perf_counter()
    await b.run(clocks)
    return clocks / (time.perf_counter() - t)


def main():
    preset = (sys.argv[1:] + [P.DEFAULT_PRESET])[0]
    cfg = P.PRESETS[preset]
    os.environ["PETRI_PRESET"] = preset
    for label, net in NETS.items():
        print(label)
        for name, mk, n in (("plain (model.py)", lambda: P.PlainCore(cfg), 50_000),
                            ("fast, no skip", lambda: P.FastCore(cfg, skip=False), 5_000_000),
                            ("fast", lambda: P.FastCore(cfg), 20_000_000),
                            ("rtl", lambda: RtlCore(cfg), 500_000),
                            ("lockstep (rtl + fast)", lambda: LockstepCore(cfg), 500_000)):
            print(f"  {name:24s} {asyncio.run(rate(mk(), net, n)):>14,.0f} clocks/s")
        print(f"  {'fast, with a device':24s} "
              f"{asyncio.run(rate(P.FastCore(cfg), net, 1_000_000, dev=True)):>14,.0f} clocks/s")


if __name__ == "__main__":
    main()
