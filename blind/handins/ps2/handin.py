"""PS/2 device-to-host transmitter on PetriChip.

The net (ps2.pn) does all the signalling: start bit, data bits, odd parity,
stop bit and every timing. The host only pushes the message's bytes, one host
word per byte, into channel 0's TX FIFO, waiting (with free reads) for room.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_asm = None


async def setup(bench):
    global _asm
    with open(os.path.join(HERE, "ps2.pn")) as f:
        _asm = await bench.load(f.read())


async def send(bench, msg):
    for v in msg:
        while (await bench.status()) >> 12 & 1:     # TX FIFO 0 full: wait (reads are free)
            await bench.run(500)
        await bench.push(0, int(v) & 0xFF)


async def finish(bench):
    rm = bench.rm
    idle = 1 << _asm.symbols["places"].index("ps2.IDLE")
    # Done when the FIFO is empty and the net is back in IDLE (gap included).
    while True:
        empty = await bench.tx_empty(0)
        mark = await bench.read(rm["MARK"])
        if empty and mark & idle:
            return
        await bench.run(1000)
