"""SDA 2506-5 erase/write controller hand-in for PetriChip (feat-safe).

Per message the host pushes into channel 0 the message's fields as bytes:
op (0 = write, 1 = erase), then data (writes only), then addr. The net does
all the bit order, the control bit, the mode select and all timing.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_state = {}


async def setup(bench):
    a = await bench.load(open(os.path.join(HERE, "sda2506.pn")).read())
    _state["idle"] = 1 << a.symbols["places"].index("IDLE")


async def send(bench, msg):
    if msg["op"] == "write":
        data = [0, msg["data"] & 0xFF, msg["addr"] & 0x7F]
    else:
        data = [1, msg["addr"] & 0x7F]
    await bench.send(0, data)          # one host word per byte; waits while full


async def finish(bench):
    # Reads only: wait until the TX FIFO is empty and the net is back in IDLE
    # (the last CE pulse has ended).
    rm = bench.rm
    while True:
        empty = await bench.tx_empty(0)
        mark = await bench.read(rm["MARK"])
        if empty and mark == _state["idle"]:
            return
        await bench.run(2000)
