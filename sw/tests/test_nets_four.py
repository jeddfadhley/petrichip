"""nets/four.pn: UART TX + UART RX + SPI controller + I2C controller running
at once on one model, each against its reference peer from test_nets.py,
plus pncheck on the linked image. Needs 4 channels (SPEC has 2)."""

import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from petri import BIG, Config  # noqa: E402
from petri.pncheck import check_text  # noqa: E402
from test_nets import (Bench, Drainer, Feeder, I2cTarget, SpiDevice,  # noqa: E402
                       UartSender, net_text, runs, rx_script, uart_decode)

CFG4 = Config(channels=4, name="spec-4ch")
B, H, Q = 16, 4, 8


@pytest.mark.parametrize("cfg", [CFG4, BIG], ids=lambda c: c.name)
@pytest.mark.parametrize("seed", [1, 2])
def test_four_at_once(cfg, seed):
    rng = random.Random(seed)
    tx = [rng.randrange(256) for _ in range(20)]
    script, rx_good, _ = rx_script(rng, B, 15, glitches=True, errs=False)
    spi = [rng.randrange(256) for _ in range(16)]
    spi_rep = [rng.randrange(256) for _ in spi]
    addr = rng.randrange(8, 120)
    i2c = [addr << 1] + [rng.randrange(256) for _ in range(7)]

    dev = SpiDevice(10, 11, 15, 12, spi_rep)
    tgt = I2cTarget(0, 1, addr, rng, stretch_max=4 * Q)
    snd = UartSender(9, B, script)
    rxd, spid = Drainer(1), Drainer(2)
    b = Bench(net_text("four", B=B, H=H, Q=Q), cfg,
              peers=[Feeder(0, tx), snd, rxd, Feeder(2, spi), spid, dev, tgt])
    b.push(3, i2c)
    nets = ("uart_tx", "uart_rx", "spi_ctrl", "i2c_ctrl")
    busy_all = 0
    for _ in range(9000):
        b.clock()
        if all(not b.marked(f"{n}.IDLE") for n in nets):
            busy_all += 1
    assert busy_all > 100                       # all four mid-protocol together

    frames = uart_decode(b.wave(8), B)
    assert [f[1] for f in frames] == tx and all(f[2] for f in frames)
    t0 = frames[0][0]
    assert [f[0] - t0 for f in frames] == [10 * B * i for i in range(len(tx))]
    assert rxd.got == rx_good
    assert dev.got == spi and spid.got == spi_rep
    assert tgt.trans == [i2c] and tgt.starts == tgt.stops == 1
    assert not b.marked("i2c_ctrl.ERR")
    assert set(n for lv, s, n in runs(b.wave(10)) if lv) == {H}
    scl, sda = b.wave(0), b.wave(1)
    for lv, s, n in runs(scl)[1:-1]:
        if lv and len(set(sda[s:s + n])) == 1:
            assert n == 2 * Q + 2
    assert b.faults == 0
    assert all(n.endswith(".IDLE") for n in
               (b.a.symbols["places"][i] for i in range(cfg.places) if b.m.marking >> i & 1))


def test_four_pncheck():
    rep = check_text(net_text("four"), CFG4, name="four")
    assert rep.info["complete"]
    for prop in ("1-safety", "pin-driver exclusion", "counter-action exclusion", "channel-action exclusion", "deadlock"):
        assert rep.verdict(prop) == "PASS", rep.text()
    assert rep.verdict("home-state") == "FAIL"   # sticky FRAME_ERR / ERR, as alone
