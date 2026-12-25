"""EM4305 reader-to-tag transmitter on PetriChip: host side.

The host only passes the message's fields: one byte holding the command's
3-bit code (C0 at bit 0) and, for write, the address in bits 3-6; then the
32-bit word as four bytes, least significant first. Every bit on the wire,
the parities and all timing come from em4305.pn.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CMD = {"login": 0b100, "write": 0b010, "protect": 0b011}   # C0 C1 C2 = bits 0 1 2
CH = 0
_asm = None


async def setup(bench):
    global _asm
    with open(os.path.join(HERE, "em4305.pn")) as f:
        _asm = await bench.load(f.read())


def _bytes(msg):
    first = CMD[msg["cmd"]]
    if msg["cmd"] == "write":
        first |= (int(msg["addr"]) & 0xF) << 3
    d = int(msg["data"] if "data" in msg else msg["password"]) & 0xFFFFFFFF
    return [first] + [(d >> (8 * i)) & 0xFF for i in range(4)]


async def send(bench, msg):
    await bench.send(CH, _bytes(msg))      # 5 host words, waits while the FIFO is full


async def finish(bench):
    # Return when the last command's stop bit is on the wire: the sequencer is
    # back in SI with nothing queued and the modulator is in the idle field.
    pl = _asm.symbols["places"]
    si, idle = pl.index("seq.SI" if "seq.SI" in pl else "SI"), pl.index("IDLE")
    rm = bench.rm

    async def done():
        m = await bench.read(rm["MARK"]) | (await bench.read(rm["MARK"] + 1)) << 16
        return (m >> si & 1) and (m >> idle & 1) and await bench.tx_empty(CH)
    while not await done():
        await bench.run(2000)
