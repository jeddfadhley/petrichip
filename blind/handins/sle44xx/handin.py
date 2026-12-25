"""SLE 4442 reader on PetriChip: host side.

The net (sle44xx.pn) does reset + ATR by itself after load, then runs one
command entry per control byte on channel 1. Per message the host writes:
  COUNTER crd reload = addr        (1 word, the address field as given)
  D0_FIFO cmd, addr, data          (3 words, sent on the wire LSB first)
  D1_FIFO cmd                      (1 word, a copy the net decodes)
= 5 words (limit 3 + 4 = 7). No protocol work is done here.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "sle44xx.pn")
CRD = 2           # counter index of crd in sle44xx.pn
_sym = {}


async def setup(bench):
    a = await bench.load(open(NET).read())
    _sym["places"] = a.symbols["places"]


async def _wait_d1_empty(bench):
    # The net loads D1 (and reloads crd from the reload register) when the
    # previous command is finished. Only then may crd's reload be rewritten.
    while not await bench.tx_empty(1):
        await bench.run(500)


async def send(bench, msg):
    cmd, addr, data = msg["cmd"] & 0xFF, msg["addr"] & 0xFF, msg["data"] & 0xFF
    await _wait_d1_empty(bench)
    await bench.write(bench.rm["COUNTER"] + CRD, addr)
    await bench.send(0, [cmd, addr, data])
    await bench.push(1, cmd)


async def finish(bench):
    await _wait_d1_empty(bench)
    idle = 1 << _sym["places"].index("M_IDLE")
    while True:
        lo = await bench.read(bench.rm["MARK"])
        hi = await bench.read(bench.rm["MARK"] + 1)
        if (lo | hi << 16) & idle and await bench.tx_empty(1) and await bench.tx_empty(0):
            return
        await bench.run(1000)
