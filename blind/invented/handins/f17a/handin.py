"""SEESAW sender (task f17a): the host only passes the message's bytes.

Per message the host writes: the byte count into counter 0's reload register
(1 word), then each data byte into D0_FIFO (1 word each): n + 1 words, limit
n + 4. Header, cells, their timing, the CHECK byte and the gap all come from
the net (seesaw.pn). Reads (MARK, STATUS) are free and are used only to wait.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "seesaw.pn")
_idle_bit = None


async def _wait_idle(bench):
    # IDLE is marked only after the init or the previous message's gap.
    addr = bench.rm["MARK"] + _idle_bit // 16
    while not (await bench.read(addr)) >> (_idle_bit % 16) & 1:
        pass


async def setup(bench):
    global _idle_bit
    with open(NET) as f:
        a = await bench.load(f.read())
    _idle_bit = a.symbols["places"].index("IDLE")


async def send(bench, msg):
    data = [int(v) & 0xFF for v in msg]
    await _wait_idle(bench)
    await bench.write(bench.rm["COUNTER"] + 0, len(data))   # nb reload = byte count
    await bench.send(0, data)                               # waits on TX full (reads only)


async def finish(bench):
    await _wait_idle(bench)
