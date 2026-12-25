"""PLAID sender (task f12b) for PetriChip, preset feat-safe.

setup(): load plaid.pn and run it.
send():  wait (free reads) until the net is idle, write C into counter X's
         reload register (1 word), then push the data slots of the 13 x (C+1)
         frame, rows 0..11, channels 0..C-1, as a packed MSB-first bit stream
         into D0 (ceil(12C/8) words). This bit interleaving (the order of the
         data slots) is done on the host: see NOTES.md, "host help".
         The net makes all timing, the SYNC, the framing, all row parities and
         the column-parity row.
finish(): wait (free reads) until the last frame is out and the net is idle.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "plaid.pn")

_state = {}


def _slot_bytes(msg):
    c = len(msg)
    bits = []
    for r in range(12):
        for j in range(c):
            bits.append((int(msg[j]) >> (11 - r)) & 1)
    while len(bits) % 8:
        bits.append(0)
    out = []
    for i in range(0, len(bits), 8):
        v = 0
        for b in bits[i:i + 8]:
            v = v << 1 | b
        out.append(v)
    return out


async def _wait_idle(bench):
    idle = _state["idle"]
    while True:
        m = await bench.read(bench.rm["MARK"])
        m |= (await bench.read(bench.rm["MARK"] + 1)) << 16
        if m & idle:
            return


async def setup(bench):
    a = await bench.load(open(NET).read())
    places = a.symbols["places"]
    _state["idle"] = 1 << places.index("IDLE")
    _state["xreload"] = bench.rm["COUNTER"] + a.symbols["counters"]["X"]


async def send(bench, msg):
    data = _slot_bytes(msg)
    await _wait_idle(bench)
    await bench.write(_state["xreload"], len(msg))      # C, one word
    fifo = bench.fifo(0)
    for v in data:                                       # one word per byte
        while (await bench.status()) >> 12 & 1:          # TX FIFO 0 full: wait (read)
            pass
        await bench.write(fifo, v)


async def finish(bench):
    await _wait_idle(bench)
