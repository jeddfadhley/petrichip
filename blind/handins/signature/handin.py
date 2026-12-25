"""Signature-analysis stimulus on PetriChip: host side.

The net (signature.pn) makes every START/STOP/CLOCK/DATA edge. The host only
passes the message's fields: N split into its low and high byte (two counter
reload writes) and the data bytes (one FIFO write each): ceil(N/8) + 2 words.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_state = {}


async def _wait_idle(bench, fifo=False):
    """Free reads only: wait until the previous window is over (marking is
    exactly IDLE), so the counter reloads may be rewritten. All places are
    below 16, so MARK's low word holds the whole marking. In send() the TX
    FIFO is always empty when IDLE is marked (the host pushes the next
    message's bytes only after this wait, and IDLE -> S1 takes the first
    byte one clock after it lands), so the FIFO is checked only in finish()."""
    idle = _state["idle"]
    mark = bench.rm["MARK"]
    while True:
        if await bench.read(mark) == idle and (not fifo or await bench.tx_empty(0)):
            return


async def setup(bench):
    a = await bench.load(open(os.path.join(HERE, "signature.pn")).read())
    _state["idle"] = 1 << a.symbols["places"].index("IDLE")
    _state["ctr"] = bench.rm["COUNTER"]
    assert all(p is None for p in a.symbols["places"][16:])   # marking fits MARK's low word


async def send(bench, msg):
    n = int(msg["bits"])
    data = list(msg["data"])[: (n + 7) // 8]
    await _wait_idle(bench)
    await bench.write(_state["ctr"] + 1, n & 0xFF)      # counter LO reload
    await bench.write(_state["ctr"] + 2, n >> 8)        # counter HI reload
    await bench.send(0, data)


async def finish(bench):
    await _wait_idle(bench, fifo=True)
