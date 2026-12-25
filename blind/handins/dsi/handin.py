"""DSI transmitter hand-in: the net in dsi.pn does all signalling.

The host only pushes the 8-bit level byte into channel 0's TX FIFO
(one host word per message)."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_asm = None


async def setup(bench):
    global _asm
    await bench.reset(start_high=True)          # bus idles high from clock 0
    with open(os.path.join(HERE, "dsi.pn")) as f:
        _asm = await bench.load(f.read())


async def send(bench, msg):
    # bench.send reads STATUS (free) and waits while the TX FIFO is full,
    # then pushes the one byte: one host word.
    await bench.send(0, [int(msg) & 0xFF])


async def finish(bench):
    # Wait (reads only) until the FIFO is empty and the net is back in IDLE,
    # i.e. the last frame and its stop bits are on the wire.
    idle = 1 << _asm.symbols["places"].index("dsi.IDLE")
    rm = bench.rm
    while True:
        if await bench.tx_empty(0):
            lo = await bench.read(rm["MARK"])
            hi = await bench.read(rm["MARK"] + 1)
            if (lo | hi << 16) & idle:
                return
        await bench.run(2000)
