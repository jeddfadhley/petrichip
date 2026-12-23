"""Demo 4: token ring of three chips (three Model instances running
nets/demos/token_ring.pn, cross-wired TOUT -> next TIN, sharing one
open-drain UART bus). Only one chip ever talks; every byte arrives intact;
the token is never lost or duplicated. pncheck on the chip net and on the
three-chip system net nets/demos/token_ring_system.pn."""

import random

import pytest

from petri import Model, SPEC, TT4X2, asm, config as C, regmap
from test_demos_util import demo_text, pncheck
from test_nets import uart_decode

BUS, TOUT, TIN = 0, 8, 12


class Ring:
    def __init__(self, n, B, W, first=0):
        self.cfg = SPEC
        self.a = asm.assemble_full(demo_text("token_ring", B=B, W=W), SPEC)
        self.P = {p: i for i, p in enumerate(self.a.places) if p}
        rm = regmap(SPEC)
        self.rm = rm
        self.chips = []
        for i in range(n):
            m = Model(SPEC)
            m.load(self.a.words, run=False)
            if i == first:                    # host gives this chip the token
                m.reg_write(rm["MARK"], 1 << self.P["ring.HAVE"])
            m.reg_write(rm["CTRL"], C.CTRL_RUN)
            self.chips.append(m)
        self.bus, self.talkers, self.holders = [], [], []

    def push(self, i, byte):
        self.chips[i].reg_write(self.rm["CHAN"] + 1, byte)

    def has(self, i, *places):
        return any(self.chips[i].marking >> self.P["ring." + p] & 1 for p in places)

    def clock(self):
        ms = self.chips
        bus = 1
        for m in ms:                          # wired-AND, pull-up
            if m.pin_oe & 1 and not m.pin_out & 1:
                bus = 0
        self.bus.append(bus)
        drivers = sum(1 for m in ms if m.pin_oe & 1 and not m.pin_out & 1)
        self.talkers.append([i for i in range(len(ms)) if self.has(i, "TX", "STOP")])
        self.holders.append([i for i in range(len(ms)) if self.has(i, "HAVE", "TX", "STOP")])
        assert drivers <= 1
        ins = [bus | (ms[i - 1].pin_out >> TOUT & 1) << TIN for i in range(len(ms))]
        for m, x in zip(ms, ins):
            r = m.step(x)
            assert r.faults == 0


@pytest.mark.parametrize("n,seed", [(3, 1), (3, 2), (3, 3), (5, 4)])
def test_token_ring(n, seed):
    rng = random.Random(seed)
    B, W = 16, 8
    ring = Ring(n, B, W, first=rng.randrange(n))
    sent = [[] for _ in range(n)]
    total = 0
    for t in range(60000):
        for i in range(n):
            if len(ring.chips[i].chans[0].tx) < 8 and rng.random() < 0.0006 * (i + 1):
                x = rng.randrange(256)
                ring.push(i, x)
                sent[i].append(x)
                total += 1
        ring.clock()
    for _ in range(12 * B * 8 * n):
        ring.clock()
    # only one chip ever talks, and at most one holds the token
    assert all(len(x) <= 1 for x in ring.talkers)
    assert all(len(x) <= 1 for x in ring.holders)
    # every byte arrives intact; attribute frames by who was talking
    frames = uart_decode(ring.bus, B)
    assert len(frames) == total and all(f[2] for f in frames)
    got = [[] for _ in range(n)]
    for tf, byte, _ in frames:
        (who,) = ring.talkers[tf]
        got[who].append(byte)
    assert got == sent
    # the token went round: each chip talked in ring order
    order = [ring.talkers[f[0]][0] for f in frames]
    assert total > 20 and len(set(order)) == n


def test_token_ring_idle_token_circulates():
    """With nothing to send the token goes round; hop time is exact."""
    B, W = 16, 8
    ring = Ring(3, B, W)
    for _ in range(400):
        ring.clock()
    starts = [t for t in range(1, len(ring.holders))
              if ring.holders[t] and ring.holders[t] != ring.holders[t - 1]]
    who = [ring.holders[t][0] for t in starts]
    assert who[:7] == [0, 1, 2, 0, 1, 2, 0]
    hops = {b - a for a, b in zip(starts[1:], starts[2:])}
    assert hops == {W // 2 + 3}               # HAVE->PW hop 1, synchroniser 2, filter W/2
    assert set(ring.bus) == {1}


def test_pncheck_token_ring_chip():
    pncheck(demo_text("token_ring"), SPEC, "token_ring", mutex=None)
    asm.assemble(demo_text("token_ring"), TT4X2)


def test_pncheck_token_ring_system():
    rep = pncheck(demo_text("token_ring_system"), SPEC, "token_ring_system")
    assert rep.info["states"] == 12


def test_pncheck_token_ring_system_two_tokens_fails():
    """Start with two tokens (A and B) and the talk mutex FAILS."""
    from petri.pncheck import check_text
    t = demo_text("token_ring_system").replace("B.IDLE* B.HAVE", "B.IDLE B.HAVE*")
    rep = check_text(t, SPEC, name="two")
    assert rep.verdict("mutex {A.TALK}") == "FAIL"
