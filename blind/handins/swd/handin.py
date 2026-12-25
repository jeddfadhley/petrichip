"""SWD host hand-in for PetriChip (feat-safe).

The net (swd.pn) makes every SWCLK edge, every SWDIO bit, the start/stop/park
bits, both parities, turnarounds, line reset and idle cycles. The host only
packs the message's fields into bytes:

  D0 header byte: reset -> 0x00
                  read/write -> 1 | ap << 1 | rnw << 2 | addr << 1
                  (addr is 0, 4, 8 or 12, so A[2] and A[3] land in bits 3, 4)
  D1 (write only): data, least significant byte first (4 bytes).

Host words per message: reset 1, read 1, write 5.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_marks = {}


async def setup(bench):
    a = await bench.load(open(os.path.join(HERE, "swd.pn")).read())
    places = a.symbols["places"]
    _marks["IDLE"] = 1 << places.index("IDLE")


async def send(bench, msg):
    op = msg["op"]
    if op == "reset":
        await bench.send(0, [0x00])
        return
    rnw = 1 if op == "read" else 0
    hdr = 1 | (int(msg["ap"]) & 1) << 1 | rnw << 2 | (int(msg["addr"]) & 0x0C) << 1
    await bench.send(0, [hdr])
    if op == "write":
        d = int(msg["data"]) & 0xFFFFFFFF
        await bench.send(1, [d >> (8 * i) & 0xFF for i in range(4)])


async def finish(bench):
    # Reads only: wait until the header FIFO is empty and the net is back in
    # IDLE (which it reaches only after the last idle cycles).
    rm = bench.rm
    while True:
        if await bench.tx_empty(0):
            mark = await bench.read(rm["MARK"])
            if mark & _marks["IDLE"]:
                # IDLE is also marked between a byte landing and its load;
                # the FIFO was empty before this read, so nothing is pending
                # unless a load raced it. Check the FIFO once more.
                if await bench.tx_empty(0):
                    return
        await bench.run(500)
