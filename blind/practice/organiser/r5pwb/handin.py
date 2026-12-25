"""ORGANISER'S practice hand-in for PWB (made up, not in the pool). Written by
the harness builder to test the judges; it is not a programmer session's work."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))


async def setup(bench):
    bench.asm = await bench.load(os.path.join(HERE, "pwb.pn"))


async def send(bench, msg):
    while not await bench.tx_empty(0):      # the frame before this one has its length
        pass
    await bench.write(bench.rm["COUNTER"] + 1, len(msg))
    await bench.send(0, msg)


async def finish(bench):
    idle = 1 << bench.asm.symbols["places"].index("IDLE")
    while not (await bench.tx_empty(0) and await bench.read(bench.rm["MARK"]) & idle):
        pass
