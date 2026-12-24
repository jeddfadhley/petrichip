"""Demo 1: GPIB (IEEE-488) three-wire handshake. nets/demos/gpib_talker.pn on
the model against three reference listeners of different speeds (NRFD and
NDAC are wired-OR: the bench ANDs the listeners' open-drain drives), plus
pncheck on the talker and on the whole-bus net nets/demos/gpib_bus.pn."""

import random

import pytest

from petri import SPEC, TT4X2, asm
from test_demos_util import demo_text, pncheck
from test_nets import Bench, Feeder

DAV, NRFD, NDAC = 8, 9, 10


class Listener:
    """Reference GPIB acceptor. Sees last cycle's wires. Delays are drawn
    per step from `speed` = (lo, hi) clocks.
      RDY  (NRFD high, NDAC low)  --DAV low-->  BUSY (NRFD low)
      BUSY --accept: latch DIO-->  ACC (NDAC high)
      ACC  --DAV high-->           WAIT (NDAC low)
      WAIT --ready again-->        RDY (NRFD high)"""

    def __init__(self, rng, speed):
        self.rng, self.speed = rng, speed
        self.state, self.timer = "WAIT", self._d()   # not ready at power-up
        self.nrfd, self.ndac = 0, 0
        self.got = []
        self.accept_t = []

    def _d(self):
        return self.rng.randint(*self.speed)

    def tick(self, b):
        dav = b.level(DAV)
        s = self.state
        if s == "RDY" and dav == 0:
            self.state, self.timer = "BUSY_W", self._d()
        elif s == "ACC" and dav == 1:
            self.state, self.timer = "WAIT_W", self._d()
        elif self.timer > 0:
            self.timer -= 1
        elif s == "BUSY_W":
            self.nrfd = 0
            self.state, self.timer = "BUSY", self._d()
        elif s == "BUSY":
            self.got.append(b.wire[-1] & 0xFF)
            self.accept_t.append(b.t)
            self.ndac = 1
            self.state = "ACC"
        elif s == "WAIT_W":
            self.ndac = 0
            self.state, self.timer = "WAIT", self._d()
        elif s == "WAIT":
            self.nrfd = 1
            self.state = "RDY"
        return {NRFD: self.nrfd, NDAC: self.ndac}


SPEEDS = [(0, 2), (3, 25), (40, 160)]      # fast, medium, slow


@pytest.mark.parametrize("S,seed", [(8, 1), (4, 2), (20, 3), (100, 4)])
def test_gpib_three_listeners(S, seed):
    rng = random.Random(seed)
    data = [rng.randrange(256) for _ in range(40)]
    ls = [Listener(rng, sp) for sp in SPEEDS]
    b = Bench(demo_text("gpib_talker", S=S), peers=[Feeder(0, data, 8)] + ls)
    b.until(lambda: all(len(l.got) == len(data) for l in ls) and b.wire[-1] >> DAV & 1,
            len(data) * 2000)
    b.clock(50)
    assert b.faults == 0
    for l in ls:
        assert l.got == data                          # every byte, every listener
    dav = b.wave(DAV)
    dio = [w & 0xFF for w in b.wire]
    nrfd = [x >> NRFD & 1 for x in b.inp]
    ndac = [x >> NDAC & 1 for x in b.inp]
    falls = [t for t in range(1, len(dav)) if dav[t - 1] and not dav[t]]
    rises = [t for t in range(1, len(dav)) if not dav[t - 1] and dav[t]]
    assert len(falls) == len(rises) == len(data)
    for k, (tf, tr) in enumerate(zip(falls, rises)):
        # DAV asserted only after NRFD high and NDAC low for S whole clocks,
        # exactly the input window the guard saw (2-flop synchroniser)
        assert all(nrfd[t] and not ndac[t] for t in range(tf - S - 2, tf - 2)), k
        # ... and no listener holds NRFD at that moment
        assert all(nrfd[t] for t in range(tf - S - 2, tf + 1)), k
        # data settled >= S clocks before DAV, stable while DAV is low
        last_change = max(t for t in range(1, tf + 1) if dio[t] != dio[t - 1]) \
            if any(dio[t] != dio[t - 1] for t in range(1, tf + 1)) else 0
        assert tf - last_change >= S, (k, tf, last_change)
        assert len(set(dio[tf:tr])) == 1 and dio[tf] == data[k]
        # DAV released only after every listener accepted (NDAC high)
        # and NDAC has been high for the S clocks the guard saw
        assert all(ndac[tr - S - 2:tr - 2])
        assert all(l.accept_t[k] < tr for l in ls)
        # the slowest listener sets the pace
    gaps = [r2 - r1 for r1, r2 in zip(rises, rises[1:])]
    assert min(gaps) > SPEEDS[2][0]


def test_gpib_waits_for_listeners():
    """No listener present (NDAC and NRFD both high): the talker never
    asserts DAV (the NDAC-low guard). All listeners stuck not-ready: same."""
    for lv in ({NRFD: 1, NDAC: 1}, {NRFD: 0, NDAC: 0}):
        class Stuck:
            def tick(self, b, lv=lv):
                return lv
        b = Bench(demo_text("gpib_talker"), peers=[Feeder(0, [0x55, 0xAA]), Stuck()])
        b.clock(2000)
        assert set(b.wave(DAV)) == {1}


def test_gpib_only_guarded_row_asserts_dav():
    """Structural: the one row that drives DAV low carries the guards
    NRFD high and NDAC low (so the pncheck/bus result transfers)."""
    a = asm.assemble_full(demo_text("gpib_talker"), SPEC)
    from petri import config as C
    rows = [r for r in a.rows if r and (DAV, C.PA_LOW) in r.pacts]
    assert len(rows) == 1
    assert set(rows[0].pguards) == {(NRFD, C.PG_HIGH), (NDAC, C.PG_LOW)}


def test_pncheck_gpib_talker():
    pncheck(demo_text("gpib_talker"), SPEC, "gpib_talker", mutex=None)
    asm.assemble(demo_text("gpib_talker"), TT4X2)     # fits the 4x2 too


def test_pncheck_gpib_bus():
    rep = pncheck(demo_text("gpib_bus"), SPEC, "gpib_bus")
    assert rep.info["states"] == 56


def test_pncheck_gpib_bus_catches_a_broken_talker():
    """If the talker's join forgets listener 3 (asserts DAV when only L1 and
    L2 are ready), the first mutex FAILS: the proof has teeth."""
    t = demo_text("gpib_bus").replace(
        "T.IDLE L1.RDY L2.RDY L3.RDY -> T.ASSERTING L1.RDY L2.RDY L3.RDY",
        "T.IDLE L1.RDY L2.RDY -> T.ASSERTING L1.RDY L2.RDY")
    from petri.pncheck import check_text
    rep = check_text(t, SPEC, name="broken")
    assert rep.verdict("mutex {T.ASSERTING}") == "FAIL"
