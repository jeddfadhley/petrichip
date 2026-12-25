"""I2C controller (write transfers) on PetriChip: the host side.

The net (i2c.pn) does all the signalling. The host only pushes the message's
fields into channel 0's TX FIFO: the 7-bit address as given, then each data
byte as given. One push = one host word, so a message uses 1 + len(data)
words (limit: ceil((7 + 8 len) / 8) + 4 = len + 5).

Message framing: the net sends STOP when the TX FIFO is empty after an ACK.
So send() waits (free reads) until the previous transfer is over and the net
has committed to STOP (token in P1, P2, P3 or IDLE) before pushing the next address, and keeps the FIFO topped up
while a transfer runs (one byte lasts ~4,500 clocks; a push takes ~200).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0
_idle_mask = None
_home_mask = None


async def _idle(bench):
    # Places 0-15 hold the whole net. Once the token is in P1..P3 the STOP is
    # committed and the FIFO is no longer looked at, so the next address may
    # be pushed: IDLE -> S1 takes it after the bus-free time.
    return (await bench.read(bench.rm["MARK"])) & _idle_mask


async def setup(bench):
    global _idle_mask, _home_mask
    a = await bench.load(os.path.join(HERE, "i2c.pn"))
    pl = a.symbols["places"]
    _idle_mask = sum(1 << pl.index("i2c." + n) for n in ("IDLE", "P1", "P2", "P3"))
    _home_mask = 1 << pl.index("i2c.IDLE")


async def send(bench, msg):
    while not await _idle(bench):
        pass
    await bench.send(CH, [msg["addr"]] + list(msg["data"]))


async def finish(bench):
    # The last STOP is on the wire once the token is back in IDLE
    # (and the FIFO is empty, which it is after the last message).
    while not ((await bench.read(bench.rm["MARK"])) & _home_mask
               and await bench.tx_empty(CH)):
        pass
