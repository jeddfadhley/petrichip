"""The start-high option in the harness: every core, both levels, from clock 0.

    python3 blind/judge/start_high.py [preset]

The nets are made-up toys: a blinker, and one that toggles a pin on each rise of
pin 15 (ui_in[7]), so that pad must work as an ordinary input after reset.

  levels      each core, both levels: pins 8-14 on every clock from clock 0,
              with ui_in[7] fidgeting, through a net load and a run. The four
              cores' recordings must be equal clock for clock
  RTL reset   the RTL's pads hold the level on every clock of the hold after
              rst_n rises
  release     ui_in[7] really is released: with the RTL's hold cut short the
              comparison must fail at hold 0 and pass from 5 clocks (manual, 5.3)
  mismatch    CONTROL: the model gets the opposite level, both ways round. The
              lockstep must catch it, and the pads must differ only in pins 8-14
  no option   on a preset without the option, reset(start_high=True) does nothing
  rules       reset() after the first clock is refused; reset() alone gives low
Exit status 1 if anything is not as said.
"""
import asyncio
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rtlcore                                                 # noqa: E402
from rtlcore import P                                          # noqa: E402

TOY = """pin BLINK = 8 high
pin ECHO = 9 low
pin REST = 14 high
pin IN = 15
place A* B*
A -> A after 36 do BLINK toggle
B -> B when IN rise do ECHO toggle
"""
good = True


def note(ok, name, text):
    global good
    good &= bool(ok)
    print(f"{'ok ' if ok else 'BAD'} {name:10} {text}", flush=True)


class Record:
    def __init__(self):
        self.samples = []

    def step(self, w):
        self.samples.append(w)


class Fidget:
    """ui_in[7]: a level that changes every 50 to 400 clocks, starting low."""

    def __init__(self):
        self.rng, self.left, self.level = random.Random("start-high"), 60, 0

    def step(self, wires):
        self.left -= 1
        if not self.left:
            self.left, self.level = self.rng.randrange(50, 400), self.level ^ 1
        return self.level


async def toy(cfg, core, start_high, clocks=6000):
    """(samples, clock at which the load ended, bench)."""
    b = P.Bench(cfg.name, core=core)
    rec = b.monitor(Record())
    b.ui(Fidget(), 7)
    await b.reset(start_high=start_high)
    await b.run(500)
    await b.load(TOY)
    end = b.cycles
    await b.run(clocks)
    return rec.samples, end, b


def pads(samples):
    return [w >> 8 & 0x7F for w in samples]


def lock(cfg, start_high, clocks=3000, hold=None, **kw):
    """The lockstep core after a reset at this level and some idle clocks."""
    async def go():
        core = rtlcore.LockstepCore(cfg, **kw)
        if hold is not None:
            core.rtl.HOLD = hold
        b = P.Bench(cfg.name, core=core)
        rec = b.monitor(Record())
        await b.reset(start_high=start_high)
        await b.run(clocks)
        return core, rec.samples
    return asyncio.run(go())


def main():
    preset = (sys.argv[1:] + [P.DEFAULT_PRESET])[0]
    cfg = P.PRESETS[preset]
    if not cfg.start_high:
        sys.exit(f"{preset} has no start-high option")
    for level in (True, False):
        want, got = 0x7F if level else 0, {}
        for name, mk in (("plain", P.PlainCore), ("fast", P.FastCore), ("rtl", rtlcore.RtlCore),
                         ("lockstep", rtlcore.LockstepCore)):
            core = mk(cfg)
            s, end, b = asyncio.run(toy(cfg, core, level))
            got[name], p = s, pads(s)
            # load() writes PIN_OUT once, then RUN: one level before that, the
            # net's own levels after it, and nothing between
            first = next(i for i, x in enumerate(p) if x != want)
            held = first > end - 2000 and p[first] == 0x41      # the net's `pin` lines
            echo = sum(x ^ y == 2 for x, y in zip(p[end:], p[end + 1:]))
            blink = sum((x ^ y) & 1 for x, y in zip(p[end:], p[end + 1:]))
            bad = core.mismatch if name == "lockstep" else None
            note(p[0] == want and held and echo > 5 and blink > 100 and bad is None, "levels",
                 f"start_high={level} {name}: pins 8-14 = {p[0]:#04x} at clock 0 and until the net's "
                 f"PIN_OUT at clock {first}; then {blink} blinks, {echo} echoes of ui_in[7]"
                 + (f"; {core.compared} clocks in lockstep, mismatch {bad}" if name == "lockstep" else ""))
            core.close()
        note(all(s == got["plain"] for s in got.values()), "levels",
             f"start_high={level}: the four recordings are equal, {len(got['plain'])} clocks")

        core, _ = lock(cfg, level, 1)
        r = core.rtl.reset_pads
        note({x >> 8 & 0x7F for x in r} == {want}, "RTL reset",
             f"start_high={level}: pads {want:#04x} on all {len(r)} looks from rst_n's rise to the end of the hold")

        core, s = lock(cfg, level, wrong_start=True)
        note(core.mismatch is not None and pads(s)[0] == want, "mismatch",
             f"RTL {level}, model {not level}: caught: {core.mismatch}")
        a, b = rtlcore.RtlCore(cfg), P.FastCore(cfg)
        a.reset(level)
        b.reset(not level)
        note((a.run(P.CS, 0xFF, 500)[1] ^ b.run(P.CS, 0xFF, 500)[1]) == 0x7F00, "mismatch",
             f"RTL {level}, model {not level}: the pads differ in pins 8-14 and nowhere else")

    res = {h: lock(cfg, True, hold=h)[0].mismatch for h in range(9)}
    note(res[0] is not None and all(res[h] is None for h in range(5, 9)), "release",
         "ui_in[7] let go N clocks after rst_n rises: "
         + ", ".join(f"{h} {'ok' if m is None else 'differs'}" for h, m in res.items()))

    plain = P.PRESETS["spec"]
    core, s = lock(plain, True)
    note(core.mismatch is None and set(pads(s)) == {0}, "no option",
         f"preset spec, start_high=True: pins 8-14 low on all {len(s)} clocks, RTL equal")

    async def rules():
        b = P.Bench(preset)
        await b.reset(start_high=True)
        high = b.wires >> 8 & 0x7F
        await b.reset()
        low = b.wires >> 8 & 0x7F
        await b.run(1)
        try:
            await b.reset(start_high=True)
            return high, low, False
        except RuntimeError:
            return high, low, True
    high, low, refused = asyncio.run(rules())
    note((high, low, refused) == (0x7F, 0, True), "rules",
         f"reset(start_high=True) {high:#04x}, then reset() {low:#04x}; refused after clock 0: {refused}")
    print("the start-high option behaves" if good else "SOMETHING IS WRONG")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
