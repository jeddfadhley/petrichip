"""Z80 bus generator on PetriChip: host side.

The net (z80.pn) makes every edge of CLK, every strobe and the data-bus
timing. The host only passes each machine cycle's fields: its data byte
(D0_FIFO) and its kind as a 3-bit code (D1_FIFO). Two host words per cycle.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "z80.pn")

# kind -> 3-bit code read lsb first by the net:
# bit0 = M1; else bit1 = memory (1) / I/O (0); bit2 = read (1) / write (0)
KIND = {"M1": 0b001, "MR": 0b110, "MW": 0b010, "IR": 0b100, "IW": 0b000}

DATA_CH, KIND_CH = 0, 1


async def setup(bench):
    await bench.load(open(NET).read())


async def _push(bench, ch, v):
    # wait (reads only) while the TX FIFO is full, then one host word
    while (await bench.status()) >> (12 + ch) & 1:
        pass
    await bench.push(ch, v)


async def send(bench, msg):
    for kind, byte in msg:
        await _push(bench, DATA_CH, int(byte) & 0xFF)
        await _push(bench, KIND_CH, KIND[kind])


async def finish(bench):
    rm = bench.rm
    cfg = rm["CHAN"]
    # wait until both TX FIFOs are empty (reads only)
    while not ((await bench.read(cfg + 2 * DATA_CH)) & 0x100
               and (await bench.read(cfg + 2 * KIND_CH)) & 0x100):
        pass
    # the last cycle (at most 4 T-states of 14 clocks) then completes
    await bench.run(400)
