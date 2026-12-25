"""cJTAG (IEEE 1149.7, OScan1) probe transmitter: host side.

The net (cjtag.pn) makes every TCKC/TMSC edge: the escapes, the activation,
the TAP walk and the OScan1 packets. Per message the host only passes fields:
  - len    -> COUNTER reload register of counter n (1 word)
  - v      -> its ceil(len/8) bytes, LSB first, into D0_FIFO (1 word each)
  - ir     -> one byte into D1_FIFO; this starts the scan (1 word)
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CTR_N = 2           # counter index of n in cjtag.pn
FIFO_DEPTH = 4

_st = {}


async def _wait_idle(bench):
    """Free reads: until the net sits in IDLE with both TX FIFOs empty."""
    rm = bench.rm
    idle = _st["idle"]
    while True:
        lo = await bench.read(rm["MARK"])
        hi = await bench.read(rm["MARK"] + 1)
        mark = lo | hi << 16
        if mark & idle and await bench.tx_empty(0) and await bench.tx_empty(1):
            return


async def setup(bench):
    a = await bench.load(os.path.join(HERE, "cjtag.pn"))
    _st["idle"] = 1 << a.symbols["places"].index("IDLE")


async def send(bench, msg):
    n = int(msg["len"])
    v = int(msg["tdi"])
    ir = 1 if msg["ir"] else 0
    data = [(v >> (8 * i)) & 0xFF for i in range((n + 7) // 8)]
    await _wait_idle(bench)
    await bench.write(bench.rm["COUNTER"] + CTR_N, n)
    pre, rest = data[:FIFO_DEPTH], data[FIFO_DEPTH:]
    for byte in pre:
        await bench.push(0, byte)
    await bench.push(1, ir)
    for byte in rest:
        while (await bench.status()) >> 12 & 1:     # D0 TX full
            pass
        await bench.push(0, byte)


async def finish(bench):
    await _wait_idle(bench)
