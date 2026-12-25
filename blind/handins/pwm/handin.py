"""PWM fan-control transmitter on PetriChip: host side.

The net (pwm.pn) makes every edge. Per message the host writes the duty
(percent) and the period count, unchanged, into one of two counter reload
register sets (message k uses set k % 2), then pushes one go byte into D0's
TX FIFO: 3 host words. Before writing set k % 2 it waits (free reads) until
D0's TX FIFO is empty, i.e. message k-1 has started, so message k-2 no longer
reads that set.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_state = {"k": 0}

# counter indices, as in pwm.pn
A = (0, 2)      # duty, set 0 / set 1
N = (1, 3)      # periods, set 0 / set 1


async def setup(bench):
    _state["k"] = 0
    with open(os.path.join(HERE, "pwm.pn")) as f:
        a = await bench.load(f.read())
    _state["done"] = 1 << a.symbols["places"].index("DONE")


async def send(bench, msg):
    d, n = int(msg["duty"]), int(msg["cycles"])
    s = _state["k"] % 2
    while not await bench.tx_empty(0):          # free reads
        pass
    c = bench.rm["COUNTER"]
    await bench.write(c + A[s], d)
    await bench.write(c + N[s], n)
    await bench.push(0, 0x01)                   # go
    _state["k"] += 1


async def finish(bench):
    mark = bench.rm["MARK"]
    while not (await bench.read(mark) & _state["done"]):
        pass
