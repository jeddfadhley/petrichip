"""Jobs 1 and 2: a UART sender, and a frame that ends in a CRC."""
import binascii
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "sw", "tests"), os.path.join(HERE, "..", "..", "sw")]
import published  # noqa: E402
from petri.config import PRESETS  # noqa: E402
from pio import Pio, Sm, assemble  # noqa: E402
from test_nets import Bench, Feeder, net_text, runs  # noqa: E402


def decode(wave, ns):
    """UART at 1 Mbaud from a list of levels; (bytes, worst edge error in ns).
    Every edge must lie on a whole bit from the start of its frame."""
    out, err, t = [], 0, 0
    edges = [(s * ns, lv) for lv, s, _ in runs(wave)][1:]
    lvl = lambda x: wave[int(x / ns)]  # noqa: E731
    while edges:
        t0 = edges[0][0]
        if t0 + 9500 > len(wave) * ns:
            break
        assert edges[0][1] == 0 and lvl(t0 + 500) == 0 and lvl(t0 + 9500) == 1
        out.append(sum(lvl(t0 + 1500 + 1000 * i) << i for i in range(8)))
        while edges and edges[0][0] < t0 + 9900:
            d = edges.pop(0)[0] - t0
            err = max(err, abs(d - round(d / 1000) * 1000))
    return out, err


class Dma:
    """A DMA channel paced by the machine's TX request, with the CRC sniffer
    (RP2350 datasheet 12.6.8.2), then a chained channel that sends the result."""

    def __init__(self, data):
        self.q, self.crc, self.tail = list(data), 0xFFFF, 2

    def step(self, s):
        if len(s.tx) >= s.tx_depth:
            return
        if self.q:
            b = self.q.pop(0)
            for i in range(8):
                top = self.crc >> 15 ^ b >> (7 - i) & 1
                self.crc = self.crc << 1 & 0xFFFF ^ (0x1021 if top else 0)
            s.tx.append(b)
        elif self.tail:
            self.tail -= 1
            s.tx.append(self.crc >> 8 * self.tail & 255)


def rp(data, crc, mhz=150):
    s = Sm(assemble(published.UART_TX), out=(0, 1), side=0, tx_depth=8, div=mhz / 8)
    p, d, w = Pio([s], pins=1), Dma(data), []
    if not crc:
        d.tail = 0
    for _ in range(int((len(data) + 2 * crc + 1) * 10 * mhz) + 400):
        d.step(s)
        w.append(p.out[0] & 1)
        p.step(0)
    return decode(w, 1000 / mhz)


def chip(data):
    b = Bench(net_text("uart_tx", B=50), cfg=PRESETS["feat-safe"], peers=[Feeder(0, data, 4)])
    b.clock((len(data) + 1) * 500)
    return decode(b.wave(8), 20)


if __name__ == "__main__":
    rng = random.Random(1)
    data = [rng.randrange(256) for _ in range(32)]
    for name, f in (("chip", chip), ("rp", lambda d: rp(d, False))):
        got, err = f(data)
        assert got == data
        print("job 1", name, "worst edge error ns", round(err, 1))
    got, _ = rp(data, True)
    want = binascii.crc_hqx(bytes(data), 0xFFFF)
    assert got == data + [want >> 8, want & 255]
    print("job 2 rp: 32 bytes and CRC", hex(want), "decoded")
