"""Job 6: GPIB three-wire talker, against the three listeners of
sw/tests/test_demos_gpib.py. nets/demos/gpib_talker.pn, and one state machine."""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "sw", "tests"), os.path.join(HERE, "..", "..", "sw")]
from explore import search  # noqa: E402
from petri.config import PRESETS  # noqa: E402
from pio import Pio, Sm, assemble  # noqa: E402
from test_demos_gpib import DAV, NDAC, NRFD, SPEEDS, Listener  # noqa: E402
from test_demos_util import demo_text  # noqa: E402
from test_nets import Bench, Feeder  # noqa: E402

CFG = PRESETS["feat-safe"]

TALKER = """
; OUT and MOV PINDIRS pins: DIO1-8, output level always 0, so a driven pin is a
; low. IN pin 0 is NRFD, 1 is NDAC. SET pin is DAV. 150 MHz: 24 cycles = 160 ns.
.wrap_target
    pull
    mov osr, ~osr
    out pindirs, 8  [23]    ; the data, then 160 ns to settle
    wait 0 pin 1            ; NDAC low: someone is listening
    wait 1 pin 0            ; NRFD high: everyone is ready
    set pins, 0             ; DAV low
    wait 1 pin 1            ; NDAC high: everyone has the byte
    set pins, 1
.wrap
"""
BROKEN = TALKER.replace("    wait 1 pin 0            ; NRFD high: everyone is ready\n", "")


def talker(text=TALKER):
    s = Sm(assemble(text), out=(0, 8), set_=(DAV, 1), in_base=NRFD)
    return s, Pio([s], pins=1 << DAV)


class View:
    """What test_demos_gpib.Listener needs of a bench."""

    def __init__(self):
        self.wire, self.t = [], 0

    def level(self, p):
        return self.wire[-1] >> p & 1 if self.wire else 1


def run_pio(data, listeners):
    s, p = talker()
    v, todo = View(), list(data)
    dio, dav, rdy = [], [], []
    lines = 1
    while any(len(x.got) < len(data) for x in listeners) or not p.out[0] >> DAV & 1:
        if todo and len(s.tx) < 4:
            s.tx.append(todo.pop(0))
        w = 0xFF & ~(p.dirs[0] & ~p.out[0]) | p.out[0] & 1 << DAV
        if p.t % 3 == 0:                        # listeners run on the same 20 ns clock
            ds = [x.tick(v) for x in listeners]
            nrfd, ndac = all(d[NRFD] for d in ds), all(d[NDAC] for d in ds)
            lines = nrfd << NRFD | ndac << NDAC
            v.wire.append(w)
            v.t += 1
        dio.append(w & 0xFF)
        dav.append(w >> DAV & 1)
        rdy.append(lines)
        p.step(w | lines)
        assert p.t < 10 ** 6
    return dio, dav, rdy


def check(dio, dav, rdy, ns, settle=160):
    """Independent check of the waves. Returns (bytes seen, worst ns from
    everyone ready (and settled) to DAV low, worst ns from all accepted to DAV high)."""
    fall, rise, got = 0, 0, []
    last = ready = acc = 0
    ok = lambda x: x >> NRFD & 1 and not x >> NDAC & 1  # noqa: E731
    for t in range(1, len(dav)):
        if dio[t] != dio[t - 1]:
            assert dav[t], "data moved while DAV was low"
            last = t
        if ok(rdy[t]) and not ok(rdy[t - 1]):
            ready = t
        if rdy[t] >> NDAC & 1 and not rdy[t - 1] >> NDAC & 1:
            acc = t
        if dav[t - 1] and not dav[t]:
            assert ok(rdy[t - 1]) and ok(rdy[t]), "DAV fell while a listener was not ready"
            assert (t - last) * ns >= settle - 0.01, "data not settled"
            fall = max(fall, (t - ready) * ns)
            got.append(dio[t])
        if dav[t] and not dav[t - 1]:
            assert rdy[t - 1] >> NDAC & 1
            rise = max(rise, (t - acc) * ns)
    return got, fall, rise


def measured():
    """The net version that was measured. The file in nets/ was changed afterwards:
    S = 100, and DAV also waits S clocks before it is released."""
    now, then = "when NDAC high after S-1 do DAV high", "when NDAC high do DAV high"
    text = demo_text("gpib_talker", S=8)
    assert text.count(now) == 1
    return text.replace(now, then)


def run_chip(data, listeners):
    b = Bench(measured(), cfg=CFG, peers=[Feeder(0, data, 4)] + listeners)
    b.until(lambda: all(len(x.got) == len(data) for x in listeners) and b.wire[-1] >> DAV & 1, 10 ** 6)
    assert not b.faults
    return [w & 0xFF for w in b.wire], b.wave(DAV), b.inp


def campaign(n=30, seed=1):
    out = {}
    for name, run, ns in (("chip", run_chip, 20), ("rp", run_pio, 20 / 3)):
        for kind, speeds in (("three speeds", SPEEDS), ("all fast", [(0, 0)] * 3)):
            rng = random.Random(seed)
            data = [rng.randrange(256) for _ in range(n)]
            ls = [Listener(rng, s) for s in speeds]
            w = run(data, ls)
            got, fall, rise = check(*w, ns)
            assert got == data and all(x.got == data for x in ls)
            out[name, kind] = (round(fall), round(rise), round(len(w[1]) * ns / n))
    return out


def no_listener():
    s, p = talker()
    s.tx = [0x55]
    for _ in range(3000):
        p.step(1 << NRFD | 1 << NDAC)
    return p.out[0] >> DAV & 1 == 1


NEXT = {"WAIT": "RDY", "BUSY": "ACC"}           # steps a listener takes when it likes


def exhaust(text=TALKER):
    """The talker with three listeners that take any time at all over each step."""
    s, p = talker(text)
    p.s1 = p.s2 = 0

    def lines(ls):
        return all(x == "RDY" for x in ls) << NRFD | all(x == "ACC" for x in ls) << NDAC

    def moves(p, ls):
        dav = p.out[0] >> DAV & 1
        opts = []
        for x in ls:
            o = [x]
            if x in NEXT:
                o.append(NEXT[x])
            elif x == "RDY" and not dav:
                o.append("BUSY")
            elif x == "ACC" and dav:
                o.append("WAIT")
            opts.append(o)
        fill = (lambda p: s.tx.append(0x55)) if not s.tx else None
        return [(act, lines(new), new) for a in opts[0] for b in opts[1] for c in opts[2]
                for new in [(a, b, c)] for act in ([None, fill] if fill else [None])]

    dav0 = [1]

    def after(p, ls, new):
        before = dav0[0]                        # DAV before this clock, kept in the state
        now = p.out[0] >> DAV & 1
        if ls[3] and not now and any(x != "RDY" for x in new):
            return "DAV fell while a listener was not ready", None
        return None, new + (now,)

    def moves4(p, ls):
        return moves(p, ls[:3])
    return search(p, ("WAIT",) * 3 + (1,), moves4, after)


if __name__ == "__main__":
    for k, v in campaign().items():
        print(k, "ns ready->DAV low %d, accepted->DAV high %d, per byte %d" % v)
    print("no listener: DAV stays high", no_listener())
    print("exhaustive:", exhaust())
    print("without the NRFD wait:", exhaust(BROKEN))
    print("instructions", len(assemble(TALKER).words))
