"""PetriChip hand-in: quadrature (2-bit Gray code) encoder output.

The net (graycode.pn) makes every edge and all timing. Per message the host
writes two words: the count |msg| into counter 0's reload register, and the
sign (0 = +, 1 = -) as one byte into D0's TX FIFO. It writes only when the
FIFO is empty, i.e. after the net has taken the previous move (the net's
load and reload happen at the same edge), so the reload register is never
changed under a pending move.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "graycode.pn")
_state = {}


async def _wait_fifo_empty(bench):
    while not await bench.tx_empty(0):
        pass


async def setup(bench):
    with open(NET) as f:
        text = f.read()
    _state["asm"] = await bench.load(text)


async def send(bench, msg):
    msg = int(msg)
    sign = 1 if msg < 0 else 0
    count = abs(msg)
    await _wait_fifo_empty(bench)
    await bench.write(bench.rm["COUNTER"] + 0, count)   # count field
    await bench.push(0, sign)                           # sign field


async def finish(bench):
    places = _state["asm"].symbols["places"]
    idle = 1 << places.index("IDLE")
    # FIFO empty first: then the last move has been taken (load fired), so
    # IDLE marked afterwards means that move is complete.
    await _wait_fifo_empty(bench)
    while True:
        lo = await bench.read(bench.rm["MARK"])
        hi = await bench.read(bench.rm["MARK"] + 1)
        if (lo | hi << 16) & idle:
            return
