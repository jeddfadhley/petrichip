"""Demo 2: I2C protocol referee (nets/demos/i2c_referee.pn). A random legal
bus (reads, writes, repeated START, random quarter periods) must never raise
the alarm; injected faults of four types must each be caught by the right
row, once, with ALARM high until the host clears ERR."""

import random
from collections import Counter

import pytest

from petri import SPEC
from test_demos_util import demo_text, pncheck
from test_nets import Bench

SCL, SDA, ALARM = 12, 13, 8
TO = 400

ERROR_ROWS = {
    "start_mid": [": H -> HUNT E1", "AKH -> HUNT E1"],     # SDA fall rows (nth 0)
    "sda_change": [": H -> HUNT E1", "AKH -> HUNT E1"],    # SDA rise rows (nth 1)
    "nack": ["AKL -> HUNT E1"],
    "timeout": ["WD -> WDF E2"],
}


class Bus:
    """I2C controller+target as a level script: (scl, sda) per clock."""

    def __init__(self, Q):
        self.Q, self.lv = Q, []
        self.scl = self.sda = 1

    def hold(self, scl, sda, n):
        self.scl, self.sda = scl, sda
        self.lv += [(scl, sda)] * n

    def idle(self, n):
        self.hold(1, 1, n)

    def start(self):                      # from idle, or SCL low (repeated)
        Q = self.Q
        if not self.scl:
            self.hold(0, self.sda, Q); self.hold(0, 1, Q); self.hold(1, 1, 2 * Q)
        self.hold(1, 0, 2 * Q); self.hold(0, 0, Q)

    def stop(self):
        Q = self.Q
        if self.scl:
            self.hold(0, self.sda, Q)
        self.hold(0, self.sda, Q); self.hold(0, 0, Q); self.hold(1, 0, 2 * Q); self.hold(1, 1, 2 * Q)

    def bit(self, v, fault=None, low_extra=0):
        Q = self.Q
        self.hold(0, self.sda, Q + low_extra); self.hold(0, v, Q)
        if fault == "start_mid":          # v must be 1: SDA falls with SCL high
            self.hold(1, v, Q); self.hold(1, 0, Q)
        elif fault == "sda_change":       # v must be 0: SDA rises with SCL high
            self.hold(1, v, Q); self.hold(1, 1, Q)
        else:
            self.hold(1, v, 2 * Q)
        self.hold(0, self.sda, 1)

    def byte(self, b, ack, fault=None, at=None, low_extra=0):
        """8 bits MSB first then the ACK bit (0 = ACK). `fault` at bit index
        `at` (1..8, 8 = the ACK bit); low_extra stretches that bit's low."""
        bits = [b >> (7 - i) & 1 for i in range(8)] + [ack]
        for i, v in enumerate(bits):
            f = fault if at == i else None
            if f == "start_mid":
                v = 1
            elif f == "sda_change":
                v = 0
            self.bit(v, f, low_extra if at == i and fault == "timeout" else 0)
            if f in ("start_mid", "sda_change"):
                return False              # the byte is abandoned
        return True


def transaction(rng, bus, fault=None):
    """One random legal transaction (1-2 segments joined by a repeated
    START); with `fault`, one fault of that type somewhere in it."""
    segs = rng.randint(1, 2)
    fseg = rng.randrange(segs)
    bus.start()
    for s in range(segs):
        if s:
            bus.start()                   # repeated START
        rw = rng.randrange(2)
        addr = rng.randrange(8, 120) << 1 | rw
        nd = rng.randint(1, 4)
        f = fault if s == fseg else None
        # fault position: byte index (0 = address) and bit (1..8)
        if f == "nack":
            fb = rng.choice([0] + ([] if rw else list(range(1, nd + 1))))
            fbit = None
        elif f:
            # a START needs SDA high first: on the ACK bit that would be a
            # NACK, caught before the START, so start_mid avoids bit 8
            fb, fbit = rng.randrange(nd + 1), rng.randint(1, 7 if f == "start_mid" else 8)
        else:
            fb = fbit = None
        for k in range(nd + 1):
            byte = addr if k == 0 else rng.randrange(256)
            if k == 0 or not rw:
                ack = 0                   # target ACKs address and writes
            else:
                ack = 1 if k == nd else 0  # controller NACKs the last read
            if f == "nack" and k == fb:
                ack = 1
            if not bus.byte(byte, ack, f if k == fb else None, fbit, TO + 50):
                bus.stop()
                return
            if f == "nack" and k == fb:
                bus.stop()
                return
    bus.stop()


class Player:
    def __init__(self):
        self.lv, self.i = [], 0

    def tick(self, b):
        s, d = self.lv[self.i] if self.i < len(self.lv) else (1, 1)
        self.i += 1
        return {SCL: s, SDA: d}


def err_row_counts(b):
    out = {}
    for kind, names in ERROR_ROWS.items():
        nth = {"start_mid": 0, "sda_change": 1}.get(kind)
        out[kind] = sum(len(b.fire_times(n, nth)) for n in names)
    return out


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_referee_random_bus_with_faults(seed):
    rng = random.Random(seed)
    pl = Player()
    b = Bench(demo_text("i2c_referee", TO=TO), peers=[pl])
    b.clock(10)
    detected, injected = Counter(), Counter()
    kinds = ["start_mid", "sda_change", "nack", "timeout"]
    for k in range(48):
        fault = kinds[(k // 2) % 4] if k % 2 else None
        bus = Bus(rng.randint(3, 12))
        bus.idle(rng.randint(5, 40))
        transaction(rng, bus, fault)
        bus.idle(20)
        before = err_row_counts(b)
        t0 = len(b.wave(ALARM))
        pl.lv, pl.i = bus.lv, 0
        b.clock(len(bus.lv))
        after = err_row_counts(b)
        diff = {x: after[x] - before[x] for x in kinds}
        alarm = b.wave(ALARM)[t0:]
        if fault is None:
            assert sum(diff.values()) == 0, (k, diff)    # no false alarm
            assert set(alarm) == {0}
        else:
            injected[fault] += 1
            assert diff == {x: int(x == fault) for x in kinds}, (k, fault, diff)
            assert alarm[-1] == 1 and b.marked("ref.ERR")
            detected[fault] += 1
            b.token_clr("ref.ERR")
            b.clock(4)
            assert b.wave(ALARM)[-1] == 0
        assert b.marked("ref.IDLE")
    assert detected == injected and all(injected[x] == 6 for x in kinds)
    assert b.faults == 0


def test_referee_legal_long_low_is_not_timeout():
    """SCL low for TO-10 clocks (slow, legal clock stretching) is quiet."""
    pl = Player()
    b = Bench(demo_text("i2c_referee", TO=TO), peers=[pl])
    bus = Bus(6)
    bus.idle(10); bus.start()
    bus.byte(0xA0, 0, "timeout", 3, TO - 10 - 12)   # low = Q + extra + Q
    bus.byte(0x11, 0); bus.stop(); bus.idle(10)
    pl.lv = bus.lv
    b.clock(len(bus.lv))
    assert sum(err_row_counts(b).values()) == 0 and set(b.wave(ALARM)) == {0}


def test_pncheck_i2c_referee():
    rep = pncheck(demo_text("i2c_referee"), SPEC, "i2c_referee", home="FAIL")  # sticky ERR
    assert rep.info["states"] < 10000
