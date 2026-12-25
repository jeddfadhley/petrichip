"""IEEE 1284 compatibility-mode host (forward) on PetriChip.

The net (parallel.pn) does all signalling: it waits for Busy low, copies each
byte from channel 0's TX FIFO onto D0-D7, waits the setup time, pulses nStrobe
and holds the data. The host only pushes the message's bytes into D0_FIFO,
one host word per byte, waiting (with free STATUS reads) while the FIFO is full.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0
_marks = {}


async def setup(bench):
    await bench.reset(start_high=True)      # nStrobe (pin 8) high from clock 0
    a = await bench.load(os.path.join(HERE, "parallel.pn"))
    _marks["idle"] = 1 << a.symbols["places"].index("lpt.IDLE")


async def send(bench, msg):
    await bench.send(CH, [int(b) & 0xFF for b in msg])


async def finish(bench):
    # Done when the FIFO is empty and the net is back in IDLE (last hold over).
    rm = bench.rm
    while True:
        if await bench.tx_empty(CH):
            lo = await bench.read(rm["MARK"])
            hi = await bench.read(rm["MARK"] + 1)
            if (lo | hi << 16) == _marks["idle"]:
                return
        await bench.run(100)
