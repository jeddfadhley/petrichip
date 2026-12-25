"""HEXPAIR sender (f02a) on PetriChip.

The host passes only the message's values: the symbol count n (written to
the reload register of counter NS) and the 5n payload bits, packed MSB first
into ceil(5n/8) bytes on D0's TX FIFO. That is ceil(5n/8) + 1 host words.
The net does the bits, the CRC-5, the pair coding, LEAD, END and all timing.
Reads (free) are used only to wait until the net is idle again.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "hexpair.pn")

_st = {}


async def setup(bench):
    a = await bench.load(open(NET).read())
    places = a.symbols["places"]
    _st["idle"] = places.index("IDLE")
    _st["ns"] = a.symbols["counters"]["NS"]


async def _wait_idle(bench):
    i = _st["idle"]
    addr = bench.rm["MARK"] + i // 16
    while not (await bench.read(addr)) >> (i % 16) & 1:
        pass


def _pack(symbols):
    bits = []
    for d in symbols:
        bits += [(d >> k) & 1 for k in range(4, -1, -1)]
    while len(bits) % 8:
        bits.append(0)
    out = []
    for i in range(0, len(bits), 8):
        v = 0
        for b in bits[i:i + 8]:
            v = v << 1 | b
        out.append(v)
    return out


async def send(bench, msg):
    syms = [int(x) for x in msg]
    await _wait_idle(bench)                      # previous message fully sent
    await bench.write(bench.rm["COUNTER"] + _st["ns"], len(syms))
    await bench.send(0, _pack(syms))


async def finish(bench):
    await _wait_idle(bench)
