"""USB low-speed signalling transmitter on PetriChip: the host side.

The net (usb_ls_tx.pn) makes every bit on the wire: SYNC, the PID check
nibble, CRC16, NRZI, bit stuffing, EOP and all timing. Per message the host
writes only:
    COUNTER nb reload = number of data bytes            (1 word)
    D0_FIFO <- PID code (4 bits), then the data bytes  (1 + n words)
so n + 2 words against a limit of n + 5.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "usb_ls_tx.pn")
FIFO_DEPTH = 4

_st = {}


async def _idle(bench):
    """True when the net sits in IDLE (previous packet done) and D0's TX
    FIFO is empty. Reads only."""
    mark = await bench.read(bench.rm["MARK"])
    if not mark >> _st["idle"] & 1:
        return False
    cfg = await bench.read(bench.rm["CHAN"] + 0)       # D0_CFG, bit 8 = TX empty
    return bool(cfg >> 8 & 1)


async def _wait_idle(bench):
    while not await _idle(bench):
        await bench.run(50)


async def setup(bench):
    a = await bench.load(NET)
    _st["idle"] = a.symbols["places"].index("IDLE")
    _st["nb"] = bench.rm["COUNTER"] + a.symbols["counters"]["nb"]


async def send(bench, msg):
    pid = int(msg["pid"]) & 0xF
    data = [int(b) & 0xFF for b in msg.get("data", [])]
    n = len(data)
    fifo = bench.fifo(0)
    await _wait_idle(bench)
    await bench.write(_st["nb"], n)                   # byte count for this packet
    first = data[:FIFO_DEPTH - 1]
    await bench.write_burst(fifo, [pid] + first)      # PID starts the packet
    pushed = len(first)
    while pushed < n:
        left = await bench.read(_st["nb"])            # bytes the net has not loaded
        if left == 0:                                 # not reloaded yet: PID may still be queued
            occupied = 1 + pushed
        else:
            occupied = pushed - (n - left)
        free = FIFO_DEPTH - occupied
        if free > 0:
            k = min(free, n - pushed)
            await bench.write_burst(fifo, data[pushed:pushed + k])
            pushed += k


async def finish(bench):
    await _wait_idle(bench)
    await bench.run(100)                              # J after the last EOP
