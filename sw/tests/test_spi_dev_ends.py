"""How a transfer to nets/spi_dev.pn may end, on the model.

A replayed recording of a real sensor (adns5020, notes/OUTSIDE-DECODERS.md) rests
its clock high and raises chip select before the clock falls. The first version
of the net dropped the last byte of every such transfer and raised no flag."""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from petri.config import DEFAULT, SPEC
from test_nets import Bench, Drainer, net_text

SIZES = [pytest.param(SPEC, id="spec"), pytest.param(DEFAULT, id="feat-safe")]


class Controller:
    """Transfers of whole bytes plus `extra` bits. `end`: "high", chip select
    rises while the clock is high; "together", on the clock that it falls;
    "low", after it has fallen. The clock rests high for "high", else low."""

    def __init__(self, transfers, half, end, extra=0):
        rest = int(end == "high")
        lv = [(1, rest, 0)] * 60
        self.quiet = []                                 # clocks with chip select long high
        for t in transfers:
            lv += [(0, rest, 0)] * half
            bits = [x >> i & 1 for x in t for i in range(7, -1, -1)] + [1] * extra
            for bit in bits:
                lv += [(0, 0, bit)] * half + [(0, 1, bit)] * half
            if end == "low":
                lv += [(0, 0, 0)] * half
            lv += [(1, rest, 0)] * 900                  # time for the host to read 4 bytes
            self.quiet.append(len(lv) - 1)
        self.lv = lv

    def tick(self, b):
        cs, sck, mosi = self.lv[min(b.t, len(self.lv) - 1)]
        return {15: cs, 10: sck, 11: mosi}


def run(cfg, half, end, extra=0, seed=1):
    rng = random.Random(seed)
    sent = [[rng.randrange(256) for _ in range(n)] for n in (2, 1, 4, 3, 2)]
    ctl, dr = Controller(sent, half, end, extra), Drainer(0)
    b = Bench(net_text("spi_dev"), cfg, peers=[ctl, dr])
    b.clock(len(ctl.lv))
    assert b.faults == 0 and not b.m.chans[0].overrun
    assert all(b.oe_hist[t] >> 2 & 1 == 0 for t in ctl.quiet)      # MISO let go
    assert b.marked("spi_dev.IDLE")
    return dr.got, sum(sent, [])


@pytest.mark.parametrize("half", [6, 8, 12])
@pytest.mark.parametrize("end", ["high", "together", "low"])
@pytest.mark.parametrize("cfg", SIZES)
def test_every_byte_arrives(cfg, end, half):
    got, sent = run(cfg, half, end)
    assert got == sent


@pytest.mark.parametrize("extra", [1, 7])
@pytest.mark.parametrize("end", ["high", "together", "low"])
@pytest.mark.parametrize("cfg", SIZES)
def test_a_part_byte_is_not_stored(cfg, end, extra):
    got, sent = run(cfg, 8, end, extra)
    assert got == sent


def test_overrun_is_flagged():
    """A host that never empties the 4-byte FIFO: 4 bytes stay, and the flag is up."""
    ctl = Controller([[1, 2, 3, 4, 5, 6]], 8, "high")
    b = Bench(net_text("spi_dev"), DEFAULT, peers=[ctl])
    b.clock(len(ctl.lv))
    assert list(b.m.chans[0].rx) == [1, 2, 3, 4] and b.m.chans[0].overrun
