"""Qi packet transmitter on PetriChip: host side.

The host only pushes the message bytes (header, then message bytes) into
channel 0's TX FIFO, one host word per byte. Preamble, start/parity/stop
bits, the checksum and the bi-phase timing all come from qi.pn.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_sym = {}


def _mask(names):
    places = _sym["places"]
    return sum(1 << places.index(n) for n in names)


async def _marking(bench):
    lo = await bench.read(bench.rm["MARK"])
    hi = await bench.read(bench.rm["MARK"] + 1)
    return lo | hi << 16


async def _wait_mark(bench, mask, step=2000):
    while not (await _marking(bench)) & mask:
        await bench.run(step)


async def setup(bench):
    await bench.reset(start_high=True)          # the Qi line idles high from clock 0
    a = await bench.load(open(os.path.join(HERE, "qi.pn")).read())
    _sym["places"] = a.symbols["places"]


async def send(bench, msg):
    full = 1 << 12                               # STATUS: D0 TX full
    # The previous packet's checksum byte must be out of the way first
    # (CSM/FIN still marked means it is being sent).
    busy = _mask(["CSM", "FIN"])
    while (await _marking(bench)) & busy:
        await bench.run(2000)
    for b in msg:
        while (await bench.status()) & full:
            await bench.run(2000)                # a byte leaves every 275,000 clocks
        await bench.push(0, b & 0xFF)
    # The net pushes the checksum into the same FIFO once it finds it empty
    # after the last byte; wait for that before the next message's bytes.
    await _wait_mark(bench, _mask(["CSM", "FIN"]))


async def finish(bench):
    # The closing transition is made by FIN -> Q1.
    await _wait_mark(bench, _mask(["Q1"]))
