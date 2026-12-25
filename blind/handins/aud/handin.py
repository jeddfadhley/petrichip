"""AUD branch-trace transmitter: host side.

The host only passes the address bytes: the four bytes of each message, low
byte first, once into D0's TX FIFO (output) and once into D3's (compare and
copy). 8 host words per message. The net chooses the output size, makes AUDCK,
AUDSYNC and AUDATA, and keeps the previous address itself.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
X, OLD, NEW = 0, 1, 3
_st = {}


async def _idle(bench):
    """True when the net is back in its idle place CS with no bytes waiting."""
    rm = bench.rm
    bit = _st["cs"]
    mark = await bench.read(rm["MARK"] + bit // 16)
    if not (mark >> (bit % 16)) & 1:
        return False
    for ch in (X, NEW):
        if not await bench.tx_empty(ch):
            return False
    return True


async def _wait_idle(bench):
    while not await _idle(bench):
        await bench.run(200)


async def setup(bench):
    a = await bench.load(os.path.join(HERE, "aud.pn"))
    _st["cs"] = a.symbols["places"].index("CS")
    # The first compare needs some "previous address" bytes to read; their
    # value does not matter (the first message is always sent with 32 bits).
    for _ in range(4):
        await bench.push(OLD, 0)


async def send(bench, msg):
    await _wait_idle(bench)
    b = [(msg >> (8 * i)) & 0xFF for i in range(4)]
    for v in b:
        await bench.push(X, v)
    for v in b:
        await bench.push(NEW, v)


async def finish(bench):
    await _wait_idle(bench)
