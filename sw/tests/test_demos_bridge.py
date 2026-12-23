"""Demo 3: UART RX -> SPI TX bridge with backpressure
(nets/demos/uart_spi_bridge{2,4}.pn). A CTS-honouring UART sender with
random gaps feeds the chip; a reference SPI device (mode 0, LSB first)
collects the bytes. No byte lost, duplicated or reordered, whichever side
is slower; CTS_N throttles when SPI is the bottleneck."""

import os
import random
import subprocess
import sys

import pytest

from petri import BIG, SPEC
from test_demos_util import DEMOS, demo_text, pncheck
from test_nets import Bench

URX, CTS_N, SCK, MOSI, CS_N = 12, 9, 10, 11, 8
NETS = {2: ("uart_spi_bridge2", SPEC), 4: ("uart_spi_bridge4", BIG)}


class CtsUart:
    """Reference UART sender (8N1, LSB first) that starts a frame only when
    it sees CTS_N low, after a random gap of 0..gap clocks."""

    def __init__(self, rng, B, data, gap):
        self.rng, self.B, self.data, self.gap = rng, B, list(data), gap
        self.lv, self.wait = [], rng.randint(0, gap)
        self.blocked = 0

    def tick(self, b):
        if not self.lv:
            if self.wait > 0:
                self.wait -= 1
            elif self.data:
                if b.level(CTS_N) == 0:
                    x = self.data.pop(0)
                    bits = [0] + [x >> i & 1 for i in range(8)] + [1]
                    self.lv = sum(([v] * self.B for v in bits), [])
                    self.wait = self.rng.randint(0, self.gap)
                else:
                    self.blocked += 1
        v = self.lv.pop(0) if self.lv else 1
        return {URX: v}


class SpiLsbDevice:
    """Reference SPI mode 0 device, LSB first, write only: samples MOSI on
    each SCK rise while CS_N is low; a CS_N frame must hold exactly 8 bits."""

    def __init__(self):
        self.got, self.bits, self.last = [], [], None

    def tick(self, b):
        now = (b.drive(SCK), b.drive(CS_N), b.drive(MOSI))
        if self.last:
            psck, pcs, _ = self.last
            if now[1] == 0 and psck == 0 and now[0] == 1:
                self.bits.append(now[2])
            if pcs == 0 and now[1] == 1:
                assert len(self.bits) == 8, self.bits
                self.got.append(sum(v << i for i, v in enumerate(self.bits)))
                self.bits = []
        self.last = now


def run(K, B, H, gap, seed, n=60):
    rng = random.Random(seed)
    name, cfg = NETS[K]
    data = [rng.randrange(256) for _ in range(n)]
    src, dev = CtsUart(rng, B, data, gap), SpiLsbDevice()
    b = Bench(demo_text(name, B=B, H=H), cfg, peers=[src, dev])
    b.until(lambda: len(dev.got) == n, n * (12 * B + 20 * H + gap + 50) + 1000)
    b.clock(40 * H)
    assert dev.got == data                    # nothing lost, duplicated, reordered
    assert b.faults == 0
    return b, src


@pytest.mark.parametrize("K", [2, 4])
@pytest.mark.parametrize("seed", [1, 2])
def test_bridge_spi_slower_throttles(K, seed):
    """SPI byte (17H + 1) much longer than a UART frame (10B): CTS_N must
    throttle the sender, and the ring stays full."""
    b, src = run(K, B=16, H=24, gap=20, seed=seed)
    cts = b.wave(CTS_N)
    assert 1 in cts and src.blocked > 0
    # throughput is the SPI's: frames back to back on CS_N
    cs = b.wave(CS_N)
    falls = [t for t in range(1, len(cs)) if cs[t - 1] and not cs[t]]
    gaps = [f2 - f1 for f1, f2 in zip(falls[K + 2:], falls[K + 3:])]
    assert set(gaps) == {17 * 24 + 1}         # 16H of bits + H of CS high + 1 hop


@pytest.mark.parametrize("K", [2, 4])
@pytest.mark.parametrize("seed", [3, 4])
def test_bridge_spi_faster_never_throttles(K, seed):
    _, src = run(K, B=24, H=4, gap=30, seed=seed)
    assert src.blocked == 0


@pytest.mark.parametrize("K", [2, 4])
@pytest.mark.parametrize("seed", [5, 6, 7])
def test_bridge_random_rates(K, seed):
    rng = random.Random(100 + seed)
    run(K, B=rng.randint(12, 40), H=rng.randint(4, 30), gap=rng.randint(0, 400),
        seed=seed, n=40)


def test_bridge_files_match_generator():
    sys.path.insert(0, DEMOS)
    import make_bridge
    for K, name in make_bridge.FILES.items():
        with open(os.path.join(DEMOS, name)) as f:
            assert f.read() == make_bridge.net(K), name


@pytest.mark.parametrize("K", [2, 4])
def test_pncheck_bridge(K):
    name, cfg = NETS[K]
    rep = pncheck(demo_text(name), cfg, name)
    assert sum(r.prop.startswith("mutex") for r in rep.results) == 3 * K
