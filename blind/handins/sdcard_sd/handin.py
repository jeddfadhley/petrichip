"""SD card bus (SD mode) host, command line: PetriChip hand-in.

The host only passes the message's fields: the command index byte and the
four argument bytes, MSB first, into D0's TX FIFO (5 host words). Framing,
start/transmission/end bits, CRC7, CLK and all timing come from sdcmd.pn.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_st = {}


async def _mark(bench):
    lo = await bench.read(bench.rm["MARK"])
    hi = await bench.read(bench.rm["MARK"] + 1)
    return lo | hi << 16


async def setup(bench):
    a = await bench.load(os.path.join(HERE, "sdcmd.pn"))
    _st["idle"] = 1 << a.symbols["places"].index("SIDLE")
    # Power-up: the net clocks RW cycles with CMD released before it goes
    # idle. Wait for that here too (reads are free).
    while not (await _mark(bench)) & _st["idle"]:
        pass


async def _wait_done(bench):
    # The last byte leaves the FIFO near the end of the argument; the net
    # reaches SIDLE again only after the CRC, the end bit and the answer
    # window (which includes the trailing cycles).
    while not await bench.tx_empty(0):
        pass
    while not (await _mark(bench)) & _st["idle"]:
        pass


async def send(bench, msg):
    c = int(msg["cmd"]) & 0xFF
    a = int(msg["arg"]) & 0xFFFFFFFF
    await bench.send(0, [c, a >> 24 & 0xFF, a >> 16 & 0xFF, a >> 8 & 0xFF, a & 0xFF])
    await _wait_done(bench)


async def finish(bench):
    # send() already returns only when its message, the answer window and
    # the trailing cycles are done.
    return
