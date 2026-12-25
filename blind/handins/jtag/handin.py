"""JTAG test bus controller on PetriChip: host side.

The net (jtag.pn) makes every TCK/TMS/TDI edge. Per message the host writes:
  COUNTER c reload  = n & 0xFF       (the length field, low 8 bits; 256 -> 0)
  D1 FIFO           = 1 for IR, 0 for DR
  D0 FIFO           = the ceil(n/8) bytes of tdi, least significant first
That is ceil(n/8) + 2 host words, within ceil((n+10)/8) + 4.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "jtag.pn")

_st = {}


async def setup(bench):
    a = await bench.load(open(NET).read())
    _st["asm"] = a
    _st["c"] = a.symbols["counters"].index("c") if isinstance(a.symbols["counters"], list) \
        else a.symbols["counters"]["c"]
    places = a.symbols["places"]
    _st["idle"] = 1 << places.index("IDLE")


def _cfg(bench, ch):
    return bench.rm["CHAN"] + 2 * ch


async def _wait_tx_empty(bench, ch):
    while not (await bench.read(_cfg(bench, ch))) & 0x100:
        pass


async def send(bench, msg):
    n = int(msg["bits"])
    v = int(msg["tdi"])
    ir = 1 if msg["reg"] == "IR" else 0
    data = [(v >> (8 * i)) & 0xFF for i in range((n + 7) // 8)]
    # The previous header must have been taken: the net reloads c from the
    # reload register in the same row, so the register is free again.
    await _wait_tx_empty(bench, 1)
    await bench.write(bench.rm["COUNTER"] + _st["c"], n & 0xFF)
    await bench.push(1, ir)
    space = 0
    for byte in data:
        while space == 0:
            s = await bench.read(_cfg(bench, 0))
            if s & 0x100:
                space = bench.cfg.fifo_depth
            elif not s & 0x200:
                space = 1
        await bench.push(0, byte)
        space -= 1


async def finish(bench):
    await _wait_tx_empty(bench, 1)
    await _wait_tx_empty(bench, 0)
    rm = bench.rm
    while True:
        lo = await bench.read(rm["MARK"])
        hi = await bench.read(rm["MARK"] + 1)
        if (lo | hi << 16) == _st["idle"]:
            return
