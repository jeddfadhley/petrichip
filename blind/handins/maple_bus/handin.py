"""Maple bus frame sender on PetriChip: the host side.

The net (maple.pn) makes every edge on SDCKA/SDCKB, computes the checksum and
finds the end of the frame (TX FIFO empty at the last bit of a byte). The host
only splits the message fields into bytes in wire order (length, src, dst,
cmd, then each data word most significant byte first) and pushes them into
channel 0's TX FIFO, in bursts timed so the 4-byte FIFO never overflows and
never runs dry.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "maple.pn")

CH = 0
CELL = 25                 # clocks per bit, as in maple.pn
BYTE = 8 * CELL           # clocks per byte on the wire
E = 12                    # start-pattern edge spacing, as in maple.pn
WORD_LAND = 196           # clocks from a burst's start to its first word landing
WORD_STEP = 128           # clocks between words of one burst
# Clocks from the first byte landing to the load of byte 1: the IDLE row
# waits E, the start pattern takes 9E, the xor/set rows 12, then 7 more cells.
LOAD1 = E + 9 * E + 12 + 7 * CELL

_sym = {}


def _frame_bytes(msg):
    words = [int(w) & 0xFFFFFFFF for w in msg["words"]]
    out = [len(words) & 0xFF, int(msg["src"]) & 0xFF, int(msg["dst"]) & 0xFF,
           int(msg["cmd"]) & 0xFF]
    for w in words:
        out += [w >> 24 & 0xFF, w >> 16 & 0xFF, w >> 8 & 0xFF, w & 0xFF]
    return out


async def _wait_idle(bench):
    """Poll MARK (reads are free) until the net is back in IDLE."""
    idle = _sym["IDLE"]
    while True:
        lo = await bench.read(bench.rm["MARK"])
        hi = await bench.read(bench.rm["MARK"] + 1)
        mark = lo | hi << 16
        if mark & idle and mark & _sym["busy"] == 0:
            return


async def setup(bench):
    a = await bench.load(NET)
    names = a.symbols["places"]
    _sym["IDLE"] = 1 << names.index("IDLE")
    _sym["busy"] = sum(1 << i for i, n in enumerate(names)
                       if n and n not in ("IDLE", "PA", "PB"))


async def send(bench, msg):
    data = _frame_bytes(msg)
    await _wait_idle(bench)
    fifo = bench.fifo(CH)
    t0 = bench.cycles
    await bench.write_burst(fifo, data[:4])
    land0 = t0 + WORD_LAND

    def load_time(m):            # when byte m (m >= 1) leaves the FIFO
        return land0 + LOAD1 + BYTE * (m - 1)

    # Byte m must land after byte m-4 has left (room in the FIFO) and well
    # before byte m is needed; aim each burst's first word 300 clocks early.
    for m in range(4, len(data), 4):
        start = load_time(m) - 300 - WORD_LAND
        if start > bench.cycles:
            await bench.run(start - bench.cycles)
        await bench.write_burst(fifo, data[m:m + 4])


async def finish(bench):
    await _wait_idle(bench)
