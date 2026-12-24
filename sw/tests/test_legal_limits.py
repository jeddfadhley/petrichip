"""modbus_rx and gpib_talker at the limits their standards allow, on the model
of the shipped chip (notes/TOLERANCE.md found the first versions short).

Modbus: MODBUS over Serial Line V1.02, 2.5.1.1. Up to 19,200 baud a pause inside
a frame is at most 1.5 characters and a silence between frames at least 3.5.
Above that the two are fixed, 750 us and 1750 us. A receiver accepts 2% error
in the sender's rate. GPIB: IEEE 488.1 T1, data settled 2 us before DAV with
open-drain drivers."""
import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from petri import asm
from petri.config import DEFAULT
from petri.pncheck import check_text
from test_demos_gpib import DAV, NDAC, NRFD, Listener
from test_demos_util import demo_text
from test_nets import Bench, Drainer, Feeder, net_text

MHZ = 50
ERRORS = [-0.02, 0.0, 0.02]                 # sender's clock: 2% fast, exact, 2% slow
SLOW_RULE = "55*B/2"                        # GAP up to 19,200 baud


class Sender:
    """8N2 characters with edges at real times, every time scaled by 1 + err.
    chars: [(byte, silence after its second stop bit, in nominal clocks)]."""

    def __init__(self, B, chars, err):
        edges, t = [(0, 1)], 3.0 + 2 * B
        for x, quiet in chars:
            for k, bit in enumerate([0] + [x >> i & 1 for i in range(8)] + [1, 1]):
                edges.append((math.ceil(t + k * B * (1 + err)), bit))
            t += (11 * B + quiet) * (1 + err)
        self.end = math.ceil(t)
        self.levels = []
        for (a, v), (b, _) in zip(edges, edges[1:] + [(self.end, 1)]):
            self.levels += [v] * (b - a)

    def tick(self, b):
        return {9: self.levels[b.t] if b.t < self.end else 1}


def receive(consts, B, chars, err):
    """(bytes, bytes received each time EOF moved)."""
    snd, dr = Sender(B, chars, err), Drainer(0)
    b = Bench(net_text("modbus_rx", **consts), DEFAULT, peers=[snd, dr])
    b.clock(snd.end)
    eof = [0] + [w >> 8 & 1 for w in b.wire]
    ends = sum(x != y for x, y in zip(eof, eof[1:]))
    assert b.faults == 0
    return dr.got, ends


def check(consts, B, pause, silence, err):
    """Two frames of two bytes, the longest pause in each, the shortest
    silence between them. The last silence ends the second frame."""
    chars = [(0xA5, pause), (0x00, silence), (0xFF, pause), (0x3C, silence)]
    assert receive(consts, B, chars, err) == ([0xA5, 0x00, 0xFF, 0x3C], 2)


@pytest.mark.parametrize("err", ERRORS)
def test_modbus_file_as_it_is_at_115200(err):
    check({}, 434, 750 * MHZ, 1750 * MHZ, err)


@pytest.mark.parametrize("err", ERRORS)
def test_modbus_characters_up_to_19200(err):
    """The rule in characters, with a short bit; its sums scale with B."""
    B = 32
    check({"B": B, "GAP": SLOW_RULE}, B, 16.5 * B, 38.5 * B, err)


def test_modbus_at_19200():
    for err in ERRORS:
        B = 50e6 / 19200
        check({"B": 2604, "GAP": SLOW_RULE}, B, 16.5 * B, 38.5 * B, err)


def test_modbus_control_first_version():
    """GAP = 3.5 characters, as it was: a legal 3.5-character silence joins two
    frames, and at 115,200 baud a legal 750 us pause splits one."""
    old = {"GAP": "77*B/2"}
    assert receive({"B": 32, **old}, 32, [(1, 38.5 * 32), (2, 99 * 32)], 0)[1] == 1
    assert receive(old, 434, [(1, 750 * MHZ), (2, 1750 * MHZ)], 0)[1] == 2


def test_modbus_two_places_reach_11064_baud():
    """GAP1 and GAP2 hold 2 x 65,536 clocks; 27.5 + 1.5 bits need 29 B."""
    def fits(B):
        asm.assemble(net_text("modbus_rx", B=B, GAP=SLOW_RULE), DEFAULT)
    assert 50e6 / 4519 < 11065 < 14400
    fits(4519)
    with pytest.raises(asm.AsmError, match="does not fit"):
        fits(4520)
    with pytest.raises(asm.AsmError, match="does not fit"):
        fits(5208)                                          # 9600 baud
    asm.assemble(net_text("modbus_rx", B=2170), DEFAULT)    # fixed timers just above 19,200


class Bus:
    """Three listeners on one wired-AND bus. After DAV falls, `delay` clocks
    later, the chip's NDAC input alone reads high for `spike` clocks."""

    def __init__(self, seed, speeds, spike=0, delay=0):
        rng = random.Random(seed)
        self.ls = [Listener(rng, s) for s in speeds]
        self.spike, self.delay, self.low, self.spikes = spike, delay, 0, 0

    def tick(self, b):
        pins = [l.tick(b) for l in self.ls]
        nrfd, ndac = (min(p[k] for p in pins) for k in (NRFD, NDAC))
        self.low = 0 if b.level(DAV) else self.low + 1
        if self.spike and self.delay < self.low <= self.delay + self.spike and not ndac:
            ndac = 1
            self.spikes += 1
        return {NRFD: nrfd, NDAC: ndac}


QUICK = [(0, 2)] * 3
SLOW = [(0, 2), (3, 25), (60, 160)]


def talk(bus, n=12):
    data = [random.Random(5).randrange(256) if i % 3 else 0x80 * (i & 1) for i in range(n)]
    b = Bench(demo_text("gpib_talker"), DEFAULT, peers=[Feeder(0, data), bus])
    for _ in range(n * 1200):
        if b.tx_len(0) == 0 and all(len(l.got) >= n for l in bus.ls):
            break
        b.clock()
    b.clock(1200)
    assert b.faults == 0
    return b, data


def test_gpib_data_settled_2us():
    b, data = talk(Bus(1, QUICK))
    assert all(l.got == data for l in b.peers[1].ls)
    dav, dio = b.wave(DAV), [w & 0xFF for w in b.wire]
    falls = [t for t in range(1, len(dav)) if dav[t - 1] and not dav[t]]
    assert len(falls) == len(data)
    changes = [t for t in range(1, len(dio)) if dio[t] != dio[t - 1]]
    t1 = [f - max(c for c in changes if c <= f) for f in falls if any(c <= f for c in changes)]
    assert min(t1) == 2 * MHZ                               # reached, and never less


@pytest.mark.parametrize("spike", [1, 7, 99])
def test_gpib_ndac_spike(spike):
    """No listener has accepted yet when NDAC reads high for a moment."""
    bus = Bus(2, SLOW, spike, 4)
    b, data = talk(bus)
    assert all(l.got == data for l in bus.ls)
    assert bus.spikes >= len(data) * min(spike, 7)          # they really happened


@pytest.mark.parametrize("net,text", [("modbus_rx", net_text), ("gpib_talker", demo_text)])
def test_pncheck(net, text):
    rep = check_text(text(net), name=net)
    assert rep.info["complete"]
    bad = [r.prop for r in rep.results if r.verdict != "PASS"]
    assert [p.split(":")[0].split()[0] for p in bad] == (["home-state"] if net == "modbus_rx" else []), rep.text()
