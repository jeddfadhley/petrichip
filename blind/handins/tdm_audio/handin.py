"""TDM16 audio transmitter on PetriChip (feat-safe).

The net (tdm.pn) makes every edge of BCLK, FS and SD. The host only splits
each 16-bit sample into its two bytes (high byte first, the sample's own
two's complement bits) and pushes byte i of a frame into TX FIFO i mod 4.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_done = 0                     # marking bits: IDLE and E0..E3 (all bytes sent)
_free = [4, 4, 4, 4]          # lower bound on free TX FIFO slots per channel


async def setup(bench):
    global _done
    with open(os.path.join(HERE, "tdm.pn")) as f:
        net = await bench.load(f.read())
    names = net.symbols["places"]
    _done = sum(1 << names.index(p) for p in ("IDLE", "E0", "E1", "E2", "E3"))


async def _push(bench, ch, byte):
    if _free[ch] == 0:
        cfg = bench.rm["CHAN"] + 2 * ch
        while True:
            v = await bench.read(cfg)         # reads are free (no host word)
            if v & 0x100:                     # TX empty
                _free[ch] = 4
                break
            if not v & 0x200:                 # TX not full
                _free[ch] = 1
                break
    await bench.push(ch, byte)                # one host word
    _free[ch] -= 1


async def send(bench, msg):
    for frame in msg:
        i = 0
        for s in frame:
            w = s & 0xFFFF
            for b in (w >> 8, w & 0xFF):
                await _push(bench, i & 3, b)
                i += 1


async def finish(bench):
    a = bench.rm["MARK"]
    for _ in range(100000):
        mark = await bench.read(a) | (await bench.read(a + 1)) << 16
        if mark & _done == _done:
            empty = True
            for k in range(4):
                if not (await bench.read(bench.rm["CHAN"] + 2 * k)) & 0x100:
                    empty = False
            if empty:
                return
        await bench.run(200)
