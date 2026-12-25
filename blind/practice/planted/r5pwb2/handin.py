"""PWB transmitter: the host only queues the message's bytes in D0's TX FIFO.

The net ends a frame when the FIFO is empty at the end of a byte, so a new
message's bytes wait (by free reads of MARK) until the net is in IDLE again.
A push in IDLE starts the frame on the next clocks, long before any later read
of MARK, so IDLE always means "everything queued so far has been sent".
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_mask = {}                      # place name -> its bit in MARK (all below place 16)


def _order(x):
    return int(f"{x:08b}"[::-1], 2)


async def setup(bench):
    a = await bench.load(os.path.join(HERE, "pwb.pn"))
    for i, name in enumerate(a.symbols["places"]):
        if name:
            _mask[name] = 1 << i


async def _wait(bench, places):
    while not (await bench.read(bench.rm["MARK"])) & places:
        pass


async def send(bench, msg):
    await _wait(bench, _mask["pwb.IDLE"])
    await bench.send(0, [_order(x) for x in msg])   # one host word per byte


async def finish(bench):
    # GAP: the last falling edge is out. IDLE: so is the gap after it.
    await _wait(bench, _mask["pwb.GAP"] | _mask["pwb.IDLE"])
