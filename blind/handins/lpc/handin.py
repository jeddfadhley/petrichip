"""LPC host (I/O and memory read cycles) on PetriChip, feat-safe.

The net (lpc.pn) makes every LCLK, LFRAME# and LAD level. The host only
passes the message's fields:
  D0: the address bytes, most significant byte first (2 for io, 4 for mem)
  D1: one byte for the cycle field, 0 = "io", 1 = "mem"
The cycle byte goes last, so the net starts a cycle only when all of its
address bytes are already in D0.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "lpc.pn")
_asm = {}


async def setup(bench):
    # Pins 8-14 start low; load() sets LFRAME# high and LCLK low.
    a = await bench.load(open(NET).read())
    _asm["idle"] = 1 << a.symbols["places"].index("IDLE")


async def send(bench, msg):
    addr = int(msg["addr"])
    if msg["cycle"] == "mem":
        data, kind = [(addr >> s) & 0xFF for s in (24, 16, 8, 0)], 1
    else:
        data, kind = [(addr >> 8) & 0xFF, addr & 0xFF], 0
    await bench.send(0, data)       # 2 or 4 words
    await bench.send(1, [kind])     # 1 word


async def finish(bench):
    # Reads only: wait until the cycle byte is taken and the net is idle again.
    rm = bench.rm
    for _ in range(10000):
        d1_empty = (await bench.read(rm["CHAN"] + 2 * 1)) & 0x100
        mark = (await bench.read(rm["MARK"])) | (await bench.read(rm["MARK"] + 1)) << 16
        if d1_empty and mark == _asm["idle"]:
            return
        await bench.run(20)
