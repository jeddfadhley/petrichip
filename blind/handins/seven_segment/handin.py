"""seven_segment hand-in: the net does all signalling; the host pushes one byte
per message (the pattern, as given) into channel 0's TX FIFO."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_st = {}


async def setup(bench):
    # Pins 0-7 float (pulled up = blank) after reset; load() sets them driven high.
    a = await bench.load(os.path.join(HERE, "seven_segment.pn"))
    names = a.symbols["places"]
    _st["done"] = (1 << names.index("IDLE")) | (1 << names.index("W0"))


async def send(bench, msg):
    # Reads are free: wait while the TX FIFO is full, then one host word.
    while (await bench.status()) >> 12 & 1:
        pass
    await bench.push(0, int(msg) & 0xFF)


async def finish(bench):
    # Reads only: return once every byte is taken and the last digit is blanked
    # (the net is in W, the blank gap, or back in IDLE with an empty FIFO).
    mark = bench.rm["MARK"]
    while True:
        if await bench.tx_empty(0):
            lo, hi = await bench.read_burst(mark, 2)
            if (lo | hi << 16) & _st["done"]:
                return
        await bench.run(500)
