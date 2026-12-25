"""MDIO (Clause 22) STA on PetriChip. The net mdio.pn makes every bit and its
timing; the host only pushes the message's fields, one per byte:

    D2_FIFO  data[15:8], data[7:0]   (write only)
    D1_FIFO  phy, reg
    D0_FIFO  1 for write, 0 for read  (last: it starts the frame)

Write: 5 host words (limit 8). Read: 3 host words (limit 6).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
COP, CA, CD = 0, 1, 2
_names = None


async def _push(bench, ch, byte):
    # STATUS bit 12+ch: TX FIFO full. Reads are free; wait for room.
    while (await bench.status()) >> (12 + ch) & 1:
        await bench.run(100)
    await bench.push(ch, byte & 0xFF)


async def setup(bench):
    global _names
    a = await bench.load(os.path.join(HERE, "mdio.pn"))
    _names = a.symbols["places"]


async def send(bench, msg):
    write = msg["op"] == "write"
    # If COP's TX FIFO is empty, every earlier message has started its frame,
    # so CA holds at most 1 byte and CD at most 2: room for this message
    # without checking each push. Otherwise check STATUS before each push.
    cop_empty = bool(await bench.read(bench.rm["CHAN"] + 2 * COP) & 0x100)
    push = bench.push if cop_empty else (lambda ch, v: _push(bench, ch, v))
    if write:
        d = int(msg["data"])
        await push(CD, d >> 8 & 0xFF)
        await push(CD, d & 0xFF)
    await push(CA, int(msg["phy"]))
    await push(CA, int(msg["reg"]))
    await push(COP, 1 if write else 0)


async def finish(bench):
    """Return when every frame is on the wire: COP's TX FIFO is empty and the
    sequencer is back in IDLE (it leaves IDLE when it loads a COP byte)."""
    idle = 1 << _names.index("IDLE")
    rm = bench.rm
    while True:
        cfg = await bench.read(rm["CHAN"] + 2 * COP)
        lo = await bench.read(rm["MARK"])
        if cfg & 0x100 and lo & idle:
            return
        await bench.run(200)
