"""NEC IR transmitter hand-in for PetriChip (feat-safe).

The host only passes the message fields: address, command and repeats, one
byte each, into channel 0's TX FIFO (3 host words per message). The net makes
the inverted bytes, the bit timing, the carrier and the 108 ms frame cycle.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "ir_nec.pn")

_asm = None


async def setup(bench):
    global _asm
    with open(NET) as f:
        _asm = await bench.load(f.read())     # LED (pin 8) low from the load on


async def send(bench, msg):
    data = [int(msg["address"]) & 0xFF, int(msg["command"]) & 0xFF, int(msg["repeats"]) & 0xFF]
    await bench.send(0, data)                 # waits (free STATUS reads) while the FIFO is full


async def finish(bench):
    """Return when the last message is on the wire: D0's FIFO is empty and the
    net is back in S_IDLE (reads only)."""
    rm = bench.rm
    idle = 1 << _asm.symbols["places"].index("S_IDLE")
    while True:
        cfg = await bench.read(rm["CHAN"])             # D0_CFG, bit 8 = TX empty
        lo = await bench.read(rm["MARK"])
        hi = await bench.read(rm["MARK"] + 1)
        mark = lo | hi << 16
        if cfg & 0x100 and mark & idle:
            return
        await bench.run(20000)
