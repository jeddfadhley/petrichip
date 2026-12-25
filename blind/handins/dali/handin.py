"""DALI forward-frame transmitter: host side. The net makes every bit."""
import os

from petri import asm  # noqa: F401  (petri is on the path via the runner)

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "dali.pn")
_asm = None


async def setup(bench):
    global _asm
    await bench.reset(start_high=True)      # pin 8 idles high from clock 0
    with open(NET) as f:
        _asm = await bench.load(f.read())   # writes PIN_OUT (LINE high), sets RUN


async def send(bench, msg):
    # Two host words: the address byte, then the data byte, as given.
    await bench.send(0, [msg["address"] & 0xFF, msg["data"] & 0xFF])


async def finish(bench):
    # Return when the FIFO is empty and the net is back in IDLE, i.e. the last
    # frame is out and its settling gap (>= 13.5 ms of high line) has passed.
    idle = 1 << _asm.symbols["places"].index("dali.IDLE")
    while True:
        if await bench.tx_empty(0):
            mark = await bench.read(bench.rm["MARK"])
            if mark & idle:
                return
        await bench.run(5000)
