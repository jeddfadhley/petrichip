"""1-Wire bus master (writes) on PetriChip: host side.

The net (onewire.pn) makes all the signalling. The host only pushes the
message bytes, as given, into channel 0's TX FIFO: one host word per byte.
Message boundaries: send() waits (free reads of MARK and D0_CFG) until the
net is idle with an empty FIFO before pushing the next message, so the net's
"D0 empty at the end of a byte" ends exactly one message.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_idle_bit = None


async def _wait_idle(bench):
    rm = bench.rm
    while True:
        mark = await bench.read(rm["MARK"])
        cfg0 = await bench.read(rm["CHAN"])          # D0_CFG, bit 8 = TX empty
        if mark & _idle_bit and cfg0 & 0x100:
            return


async def setup(bench):
    global _idle_bit
    a = await bench.load(os.path.join(HERE, "onewire.pn"))
    _idle_bit = 1 << a.symbols["places"].index("ow.IDLE")


async def send(bench, msg):
    await _wait_idle(bench)
    await bench.send(0, [int(b) & 0xFF for b in msg])


async def finish(bench):
    await _wait_idle(bench)
