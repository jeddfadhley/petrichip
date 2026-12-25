"""TESSERA-1 sender (task f16a) on PetriChip, preset feat-safe.

The net (tessera.pn) makes every bit, cell, SYNC, END, padding and gap on
LINE (pin 0). The host passes the fields in channel 0's TX FIFO, in frame
order: C, L, D0..D(L-1), then the CRC-12 as two bytes (bits 11..8, bits
7..0), and writes L into counter 1's reload register.

HOST HELP: the host computes the CRC-12 (the chip has no way to do it in the
rows that are left; see NOTES.md). Everything else comes from the net.

Host words per message: 1 (COUNTER) + 1 (C) + 1 (L) + L + 2 (CRC) = L + 5,
the limit ceil((4 + 8L) / 8) + 4 = L + 5.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "tessera.pn")
CH = 0          # channel D
NB = 1          # counter nb (data bytes)

_state = {}


def crc12(bits):
    reg = 0x5A5
    for b in bits:
        f = b ^ (reg >> 11 & 1)
        reg = (reg << 1) & 0xFFF
        if f:
            reg ^= 0x9A7
    return reg


def _bits(v, n):
    return [v >> i & 1 for i in range(n - 1, -1, -1)]


async def _marking(bench):
    lo = await bench.read(bench.rm["MARK"])
    hi = await bench.read(bench.rm["MARK"] + 1)
    return lo | hi << 16


async def _wait_gap(bench):
    """Until the net sits in GAP or IDLE. Called only when the FIFO is known
    empty (all bytes of the previous message loaded), so this is the gap after
    the previous frame, and the byte counter's reload may be rewritten."""
    idle = _state["idle_mask"]
    while not (await bench.read(bench.rm["MARK"])) & idle:
        pass


async def setup(bench):
    a = await bench.load(open(NET).read())
    places = a.symbols["places"]
    _state["idle_mask"] = (1 << places.index("GAP")) | (1 << places.index("IDLE"))


async def send(bench, msg):
    c = int(msg["chan"])
    data = [int(x) for x in msg["data"]]
    n = len(data)
    crc = crc12(_bits(c, 4) + _bits(n, 4) + [b for d in data for b in _bits(d, 8)])
    stream = [c, n] + data + [crc >> 8, crc & 0xFF]
    await _wait_gap(bench)
    await bench.write(bench.rm["COUNTER"] + NB, n)
    # The FIFO is empty: the first 4 bytes go in back to back, while the gap
    # timer still runs, so the frame never waits for a byte.
    for v in stream[:4]:
        await bench.push(CH, v)
    for v in stream[4:]:
        while (await bench.status()) >> (12 + CH) & 1:
            pass
        await bench.push(CH, v)
    while not await bench.tx_empty(CH):
        pass


async def finish(bench):
    await _wait_gap(bench)
