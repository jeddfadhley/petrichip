"""Wiegand reader hand-in: the host only passes F, FC and CN, split into bytes."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_idle_bit = None


async def setup(bench):
    global _idle_bit
    await bench.reset(start_high=True)          # D0/D1 idle high from clock 0
    with open(os.path.join(HERE, "wiegand.pn")) as f:
        a = await bench.load(f.read())
    _idle_bit = 1 << a.symbols["places"].index("IDLE")


async def _wait_idle(bench):
    rm = bench.rm
    while True:
        mark = await bench.read(rm["MARK"]) | (await bench.read(rm["MARK"] + 1)) << 16
        if mark & _idle_bit:
            return
        await bench.run(20000)


async def send(bench, msg):
    f, fc, cn = int(msg["format"]), int(msg["facility"]), int(msg["card"])
    await _wait_idle(bench)                     # previous frame and its gap done
    await bench.write(bench.rm["COUNTER"] + 0, f)   # frame length, as given
    if f == 34:
        data = [fc >> 8 & 0xFF, fc & 0xFF]
    else:
        data = [fc & 0xFF]
    data += [cn >> 8 & 0xFF, cn & 0xFF]
    for byte in data:
        await bench.push(0, byte)               # FIFO is empty: no overflow
    while (await bench.read(bench.rm["MARK"])) & _idle_bit:   # frame has started
        await bench.run(100)


async def finish(bench):
    await _wait_idle(bench)
