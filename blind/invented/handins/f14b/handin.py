"""SEESAW sender (task f14b) for PetriChip.

The host passes only the message's values: its length n (as the COUNTER 0
reload and as one byte into channel C, which also seeds the check) and the n
data bytes (into channel D). Pulses, gaps, alternation, the check byte and
the end gap all come from the net (seesaw.pn). Words per message: n + 2.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH_C, CH_D = 0, 1


async def setup(bench):
    with open(os.path.join(HERE, "seesaw.pn")) as f:
        text = f.read()
    bench._f14b = await bench.load(text)
    await bench.run(10)


def _idle_mask(bench):
    a = bench._f14b
    names = a.symbols["places"]
    return 1 << names.index("IDLE")


async def _wait_idle(bench):
    rm = bench.rm
    mask = _idle_mask(bench)
    lo, hi = rm["MARK"], rm["MARK"] + 1
    while True:
        mark = await bench.read(lo) | (await bench.read(hi)) << 16
        if mark & mask:
            return


async def send(bench, msg):
    n = len(msg)
    # The previous message must be completely out (net back in IDLE) before
    # this one's registers are touched; reads cost no host words.
    await _wait_idle(bench)
    await bench.write(bench.rm["COUNTER"] + 0, n)      # 1 word: byte count
    first = list(msg[:4])
    for v in first:                                     # FIFO is empty: no polling
        await bench.push(CH_D, v)
    await bench.push(CH_C, n)                           # 1 word: starts the message
    await bench.send(CH_D, list(msg[4:]))               # polls STATUS, 1 word per byte


async def finish(bench):
    await _wait_idle(bench)
