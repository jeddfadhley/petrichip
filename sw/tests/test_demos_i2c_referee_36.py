"""nets/demos/i2c_referee_36.pn: the I2C referee in 36 rows.

It must pass the tests of the 38-row net unchanged, agree with that net on
every clock, and run beside nets/uart_tx.pn in the shipped sizes. All of this
is on the Python model."""

import random

import pytest

import test_demos_i2c_referee as RF
from petri import SPEC, asm
from petri.config import PRESETS
from test_demos_util import demo_text, pncheck
from test_nets import Bench, Feeder, net_text, uart_decode

SHIP = PRESETS["feat-safe"]
ALARM, UTX = 8, 9
KINDS = [None, "start_mid", "sda_change", "nack", "timeout"]


def text36(name="i2c_referee", **consts):
    assert name == "i2c_referee"
    return demo_text("i2c_referee_36", **consts)


def uart(B=50):
    """The UART sender moved to pin 9 and counter 1, clear of the referee."""
    t = net_text("uart_tx", B=B)
    for a, b in (("UTX = 8", "UTX = 9"), ("n = 0 reload", "n = 1 reload")):
        assert t.count(a) == 1
        t = t.replace(a, b)
    return t


@pytest.fixture
def swapped(monkeypatch):
    monkeypatch.setattr(RF, "demo_text", text36)


# ------------------------------------------------ the 38-row net's own tests

@pytest.mark.parametrize("seed", range(1, 9))
def test_random_bus_with_faults(swapped, seed):
    RF.test_referee_random_bus_with_faults(seed)


def test_legal_long_low(swapped):
    RF.test_referee_legal_long_low_is_not_timeout()


def test_pncheck(swapped):
    RF.test_pncheck_i2c_referee()


# ------------------------------------------------------ against the 38-row net

def rare_buses():
    """Sequences the random bus never makes, so that every row fires."""
    Q, out = 6, []

    def add(f, clear=True):
        bus = RF.Bus(Q)
        bus.idle(10)
        f(bus)
        bus.idle(20)
        out.append((bus.lv, clear))

    def seq(*steps):
        def f(bus):
            bus.start()
            for name, *a in steps:
                getattr(bus, name)(*a)
            bus.stop()
        return f
    add(lambda b: b.hold(1, 0, Q))                                            # START undone at once
    add(lambda b: (b.start(), b.hold(0, 0, Q), b.hold(1, 0, Q)))              # STOP before the first bit
    add(lambda b: (b.start(), b.start(), b.byte(0xA0, 0), b.byte(0x35, 0), b.stop()))
    ack_rise = seq(("byte", 0xA0, 0), ("byte", 0x35, 0, "sda_change", 8))
    add(seq(("byte", 0xA1, 0), ("byte", 0x35, 1, "start_mid", 8)))
    add(seq(("byte", 0xA0, 1)))
    add(seq(("byte", 0xA1, 1)))
    add(ack_rise)
    add(ack_rise, False)                                                      # ERR stays set ...
    add(ack_rise, False)                                                      # ... for a second fault
    add(lambda b: (b.start(), b.hold(0, 0, RF.TO + 20), b.stop()))
    return out


def random_buses(seed, n):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        bus = RF.Bus(rng.randint(3, 14))
        bus.idle(rng.randint(5, 40))
        RF.transaction(rng, bus, rng.choice(KINDS))
        bus.idle(20)
        out.append((bus.lv, True))
    return out


def side_by_side(buses, bench):
    """Both nets on the same wires; returns the 36-row bench."""
    pa, pb = RF.Player(), RF.Player()
    a = Bench(demo_text("i2c_referee", TO=RF.TO), cfg=SHIP, peers=[pa])
    b = bench(text36(TO=RF.TO), cfg=SHIP, peers=[pb])
    for k, (lv, clear) in enumerate(buses):
        for pl in (pa, pb):
            pl.lv, pl.i = lv, 0
        for _ in lv:
            a.clock()
            b.clock()
            assert a.wire[-1] >> ALARM & 1 == b.wire[-1] >> ALARM & 1, (k, a.t)
            for p in ("ERR", "IDLE", "HUNT", "ALM"):
                assert a.marked("ref." + p) == b.marked("ref." + p), (k, p, a.t)
        if clear and a.marked("ref.ERR"):
            for x in (a, b):
                x.token_clr("ref.ERR")
                x.clock(4)
    assert a.faults == b.faults == 0
    return b


@pytest.mark.parametrize("seed", range(6))
def test_same_as_the_38_row_net(seed):
    side_by_side(random_buses(1000 + seed, 12) + rare_buses(), Bench)


# ------------------------------------------- with a UART sender, on the chip

def test_fills_the_shipped_chip():
    a = asm.assemble_full([text36(), uart()], SHIP)
    assert sum(1 for r in a.rows if r) == SHIP.rows == 40
    with pytest.raises(asm.AsmError, match="no free row left"):
        asm.assemble([demo_text("i2c_referee"), uart()], SHIP)


def test_pncheck_with_the_uart():
    rep = pncheck([text36(), uart()], SHIP, "referee and uart", home="FAIL")
    assert rep.info["states"] == 14080


def linked(bench, B=50, buses=10):
    """Faults on the bus while UART bytes go out back to back."""
    rng = random.Random(7)
    data = [rng.randrange(256) for _ in range(60)]
    pl, alone = RF.Player(), RF.Player()
    ref = Bench(text36(TO=RF.TO), cfg=SHIP, peers=[alone])
    b = bench([text36(TO=RF.TO), uart(B)], cfg=SHIP, peers=[pl, Feeder(0, data)])
    caught = 0
    for k in range(buses):
        bus = RF.Bus(rng.randint(12, 14))
        bus.idle(40)
        RF.transaction(rng, bus, KINDS[k % 5])
        bus.idle(60)
        for x in (pl, alone):
            x.lv, x.i = bus.lv, 0
        for _ in bus.lv:
            b.clock()
            ref.clock()
            assert b.wire[-1] >> ALARM & 1 == ref.wire[-1] >> ALARM & 1
        assert b.marked("ref.ERR") == (k % 5 != 0)
        if k % 5:
            caught += 1
            for x in (b, ref):
                x.token_clr("ref.ERR")
                x.clock(4)
    frames = uart_decode(b.wave(UTX), B)
    n = len(frames)
    assert caught == buses * 4 // 5 and n >= 20
    assert [f[1] for f in frames] == data[:n] and all(f[2] for f in frames)
    assert [f[0] - frames[0][0] for f in frames] == [10 * B * i for i in range(n)]
    assert b.faults == 0
    return b


def test_referee_and_uart_at_once():
    linked(Bench)
