"""SPI controller (mode 0) hand-in for PetriChip, preset feat-safe.

The net (spi.pn) makes every edge of SCK, MOSI and CS#. The host passes
only the message: its length N (two counter reload words: N & 0xFF and
N >> 8) and its N bytes (one FIFO word each). N + 2 host words per message.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0
CTR_LO, CTR_HI = 1, 2           # counter indices in spi.pn
DEPTH = 4                       # TX FIFO depth on feat-safe


async def setup(bench):
    # pins 8-14 high from clock 0, so CS# is never low before the net runs
    await bench.reset(start_high=True)
    with open(os.path.join(HERE, "spi.pn")) as f:
        await bench.load(f.read())


async def _tx_empty(bench):
    return bool(await bench.read(bench.rm["CHAN"] + 2 * CH) & 0x100)


async def send(bench, msg):
    n = len(msg)
    # Wait until every byte of the previous message has been loaded by the
    # net: then its transfer has started and has already copied the length
    # reload registers, so they may be overwritten. Reads are free.
    while not await _tx_empty(bench):
        pass
    await bench.write(bench.rm["COUNTER"] + CTR_LO, n & 0xFF)
    await bench.write(bench.rm["COUNTER"] + CTR_HI, n >> 8)
    fifo = bench.fifo(CH)
    for i, b in enumerate(msg):
        if i >= DEPTH:              # the FIFO was empty: first 4 fit for sure
            while (await bench.status()) >> (12 + CH) & 1:
                pass
        await bench.write(fifo, b)


async def finish(bench):
    rm = bench.rm
    # return when the FIFO is empty and the net is back in IDLE (CS# high)
    a_idle = 1 << 0                 # IDLE is place 0 in spi.pn
    while True:
        if await _tx_empty(bench) and (await bench.read(rm["MARK"])) & a_idle:
            return
