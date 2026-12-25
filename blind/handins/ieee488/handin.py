"""IEEE-488 controller-talker hand-in for PetriChip (feat-safe).

The net (gpib.pn) does all the signalling: ATN, EOI, DIO1-8 and the
three-wire source handshake on DAV against NRFD/NDAC.

Per message the host writes: the reload registers of counters C, N, E
(number of cmd bytes, number of data bytes, end flag), then the cmd bytes and
data bytes as given into D0's TX FIFO. That is len(cmd)+len(data)+3 words,
within the limit of len(cmd)+len(data)+5.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "gpib.pn")

_idle_mask = None


async def _wait_idle(bench):
    """Free reads only: until the net is back in IDLE with D0's FIFO empty."""
    mark = bench.rm["MARK"]
    while True:
        if await bench.read(mark) == _idle_mask and await bench.tx_empty(0):
            # read once more: IDLE is marked and no byte waits, so the net is still
            if await bench.read(mark) == _idle_mask:
                return
        await bench.run(50)


async def setup(bench):
    global _idle_mask
    await bench.reset(start_high=True)          # DIO4-8 (uo_out) start high = false
    a = await bench.load(open(NET).read())
    places = a.symbols["places"]
    _idle_mask = 1 << places.index("IDLE")
    c = a.symbols["counters"]
    bench._gpib_ctr = {n: c.index(n) if isinstance(c, list) else c[n] for n in ("C", "N", "E")}


async def send(bench, msg):
    cmd = list(msg.get("cmd", []))
    data = list(msg.get("data", []))
    end = bool(msg.get("end", False)) and bool(data)
    await _wait_idle(bench)                     # previous message fully on the wire
    base = bench.rm["COUNTER"]
    k = bench._gpib_ctr
    await bench.write(base + k["C"], len(cmd))
    await bench.write(base + k["N"], len(data))
    await bench.write(base + k["E"], 1 if end else 0)
    await bench.send(0, cmd + data)             # waits for room in the FIFO


async def finish(bench):
    await _wait_idle(bench)
