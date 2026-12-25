"""SKEW-PAIR sender (f11b) on PetriChip.

The host only passes the message's values: N (the number of integers) and
the integers, as bytes into D0's TX FIFO.  Announce, cells, lag timing, the
CRC-8 and the padding all come from the net (skewpair.pn).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "skewpair.pn")
PATTERN = 0x18        # constant tap pattern of the CRC rotation (net config)

_idle = None          # MARK bit of place IDLE


async def _wait_idle(bench):
    """Poll (reads are free) until the net is between messages: place IDLE
    marked and D0's TX FIFO empty, so the previous message has started (its
    bytes were taken) and ended (IDLE is back).  The FIFO is read first: once
    it is empty no message can start, so IDLE read afterwards is not stale."""
    mark = bench.rm["MARK"]
    while True:
        if await bench.tx_empty(0) and await bench.read(mark) & _idle:
            return
        await bench.run(500)


async def setup(bench):
    global _idle
    a = await bench.load(NET)
    _idle = 1 << a.symbols["places"].index("IDLE")
    await bench.push(2, PATTERN)          # loaded once by row INIT -> CR
    await bench.run(200)


async def send(bench, msg):
    data = [int(v) & 0xFF for v in msg["data"]]
    await _wait_idle(bench)               # the CRC is queued behind the data
    await bench.send(0, [len(data)] + data)   # N + 1 host words


async def finish(bench):
    await _wait_idle(bench)
