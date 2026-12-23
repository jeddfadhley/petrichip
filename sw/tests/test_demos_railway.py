"""Demo 7: railway interlock (nets/demos/railway.pn). Two simulated trains
obey the signals; drivers press random buttons (legal, impossible and
simultaneous); the points motor answers after a random delay. Checked
every clock: no two trains in one section, no signal cleared into an
occupied or reserved section, points never move under a cleared or
occupied facing route. pncheck proves the token invariants for every
input sequence."""

import os
import random

import pytest

from petri import SPEC, asm
from petri.pncheck import check_text
from test_demos_util import DEMOS, demo_text, pncheck
from test_nets import Bench

OCC = {"M": 8, "X": 9, "Y": 10}
PD = 11
REQ = {"XM": 12, "YM": 13, "MX": 14, "MY": 15}
PNT = 8
SIG = {"XM": 9, "YM": 10, "MX": 11, "MY": 12}


class World:
    """Trains, track circuits, points and drivers. A train occupies one
    section, or two while moving; it starts moving `react` clocks after
    seeing its signal at proceed, enters the destination after `enter`,
    clears the origin `length` clocks later."""

    def __init__(self, rng):
        self.rng = rng
        self.trains = {"t1": ["X"], "t2": ["Y"]}
        self.moving = {}             # train -> (route, phase, timer)
        self.pd = 0                  # points detection (0 normal, 1 reverse)
        self.pd_timer = None
        self.req = {r: 0 for r in REQ}
        self.req_timer = {r: 0 for r in REQ}
        self.moves = 0
        self.log = []

    def occ(self, s):
        return sum(s in v for v in self.trains.values())

    def tick(self, b):
        rng = self.rng
        # points motor: detection follows the command after 20-80 clocks
        cmd = b.drive(PNT)
        if cmd != self.pd and self.pd_timer is None:
            self.pd_timer = rng.randint(20, 80)
        if self.pd_timer is not None:
            self.pd_timer -= 1
            if self.pd_timer <= 0:
                self.pd, self.pd_timer = cmd, None
        # trains
        for tr, secs in self.trains.items():
            if tr in self.moving:
                route, phase, timer = self.moving[tr]
                if timer > 0:
                    self.moving[tr] = (route, phase, timer - 1)
                elif phase == "react":
                    secs.append(route[1])                     # head enters
                    self.moving[tr] = (route, "enter", rng.randint(10, 60))
                else:
                    secs.remove(route[0])                     # tail clears
                    del self.moving[tr]
                    self.moves += 1
                    self.log.append((b.t, tr, route))
            else:
                for r, p in SIG.items():
                    if secs == [r[0]] and b.drive(p) == 1:
                        self.moving[tr] = (r, "react", rng.randint(0, 30))
        # drivers: press any button now and then, hold it a while
        for r in REQ:
            if self.req_timer[r] > 0:
                self.req_timer[r] -= 1
                if self.req_timer[r] == 0:
                    self.req[r] = 0
            elif rng.random() < 0.004:
                self.req[r], self.req_timer[r] = 1, rng.randint(1, 300)
        d = {OCC[s]: int(self.occ(s) > 0) for s in OCC}
        d[PD] = self.pd
        d.update({REQ[r]: self.req[r] for r in REQ})
        return d


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_railway_random_drivers(seed):
    rng = random.Random(seed)
    w = World(rng)
    b = Bench(demo_text("railway"), peers=[w])
    facing_busy = None
    for _ in range(60000):
        b.clock()
        sig = {r: b.drive(p) for r, p in SIG.items()}
        # never two trains in one section
        assert all(w.occ(s) <= 1 for s in OCC), (b.t, w.trains)
        # at most one signal at proceed; a proceed signal leads into a
        # section with no train, and the train in its origin is the one
        # that will use it
        green = [r for r, v in sig.items() if v]
        assert len(green) <= 1
        for r in green:
            assert w.occ(r[1]) == 0 or any(m[0] == r for m in w.moving.values()), (b.t, r)
            if r[0] == "M":                   # facing: points detected right way
                assert w.pd == (r == "MY") and b.drive(PNT) == (r == "MY")
        # points never commanded to move while a facing move is cleared or
        # in progress
        fm = [m[0] for m in w.moving.values() if m[0] in ("MX", "MY")]
        if fm or any(sig[r] for r in ("MX", "MY")):
            want = (fm[0] if fm else [r for r in ("MX", "MY") if sig[r]][0]) == "MY"
            assert b.drive(PNT) == want and w.pd == want
    assert w.moves >= 300                     # the trains really moved (351-379)
    assert {r for _, _, r in w.log} == set(REQ)   # every route used
    assert b.faults == 0


def test_railway_simultaneous_requests():
    """All four buttons held at once, all the time: one route at a time,
    trains keep moving, still safe."""
    rng = random.Random(7)
    w = World(rng)
    w.req = {r: 1 for r in REQ}
    w.req_timer = {r: 10 ** 9 for r in REQ}
    b = Bench(demo_text("railway"), peers=[w])
    for _ in range(20000):
        b.clock()
        assert all(w.occ(s) <= 1 for s in OCC)
        assert sum(b.drive(p) for p in SIG.values()) <= 1
    assert w.moves >= 20 and b.faults == 0


def test_pncheck_railway():
    rep = pncheck(demo_text("railway"), SPEC, "railway")
    assert sum(r.prop.startswith("mutex") for r in rep.results) == 6


def test_pncheck_railway_catches_missing_reservation():
    """Forget to reserve M on route Y->M: pncheck finds two trains cleared
    into M and prints the firing sequence."""
    t = demo_text("railway").replace("YM.IDLE FREE_M -> YM.CLR", "YM.IDLE -> YM.CLR")
    t = t.replace("YM.OCC -> YM.IDLE FREE_Y", "YM.OCC -> YM.IDLE")
    rep = check_text(t, SPEC, name="broken")
    r = [x for x in rep.results if x.prop.startswith("mutex {XM.CLR XM.OCC}")][0]
    assert r.verdict == "FAIL" and r.firing_sequence


def test_railway_picture_up_to_date():
    with open(os.path.join(DEMOS, "railway.dot")) as f:
        assert f.read() == asm.assemble_full(demo_text("railway"), SPEC).dot() + "\n"
