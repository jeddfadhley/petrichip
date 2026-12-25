"""I2S transmitter hand-in: the net does all the signalling; the host only
splits each sample into its four bytes (two's complement, MSB first) and
pushes them, in one burst, into channel 0's TX FIFO."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_state = {}


def _bytes(msg):
    out = []
    for left, right in msg:
        for v in (left, right):
            v &= 0xFFFFFFFF
            out += [v >> 24 & 0xFF, v >> 16 & 0xFF, v >> 8 & 0xFF, v & 0xFF]
    return out


async def _wait_idle(bench):
    """Free reads only: wait until the net rests (FIRST or IDLE marked) and
    the TX FIFO is empty, so each burst starts a fresh, paced stream."""
    rm, mask = bench.rm, _state["idle_mask"]
    while True:
        lo = await bench.read(rm["MARK"])
        hi = await bench.read(rm["MARK"] + 1)
        if (lo | hi << 16) & mask and await bench.tx_empty(0):
            return


async def setup(bench):
    a = await bench.load(os.path.join(HERE, "i2s.pn"))
    places = a.symbols["places"]
    _state["idle_mask"] = (1 << places.index("FIRST")) | (1 << places.index("IDLE"))


async def send(bench, msg):
    await _wait_idle(bench)
    # one burst on the FIFO stream port: one host word per byte, one byte
    # landing every 128 clocks, the rate at which the net sends them
    await bench.write_burst(bench.fifo(0), _bytes(msg))


async def finish(bench):
    await _wait_idle(bench)
