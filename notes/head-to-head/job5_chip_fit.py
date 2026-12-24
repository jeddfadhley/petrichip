"""Job 5 on the chip: the 36-row referee beside the UART sender.

nets/demos/i2c_referee_36.pn (from the review; its full tests are in
sw/tests/test_demos_i2c_referee_36.py) is i2c_referee.pn with the kind of
byte in three places instead of five. This script sizes both, compares them on
every clock of random buses, runs pncheck, and runs the linked net."""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "sw", "tests"), os.path.join(HERE, "..", "..", "sw")]
import test_demos_i2c_referee as R  # noqa: E402
from petri import SPEC, asm  # noqa: E402
from petri.config import PRESETS  # noqa: E402
from petri.pncheck import check_text  # noqa: E402
from test_demos_util import demo_text, pncheck, size  # noqa: E402
from test_nets import Bench, Feeder, net_text, uart_decode  # noqa: E402

CFG = PRESETS["feat-safe"]
VARIANT = open(os.path.join(HERE, "..", "..", "nets", "demos", "i2c_referee_36.pn")).read()
SCL, SDA, ALARM, UTX = 8, 9, 8, 9


def variant_text(name="i2c_referee", **consts):
    import re
    t = VARIANT
    for k, v in consts.items():
        t, n = re.subn(rf"^const {k} = .*$", f"const {k} = {v}", t, flags=re.M)
        assert n == 1, k
    return t


def uart_text(B):
    return net_text("uart_tx", B=B).replace("n = 0", "n = 1").replace("UTX = 8", "UTX = 9")


def old_tests_on_variant():
    """The tests of the 38-row net, same thresholds, with only the net text swapped."""
    keep = R.demo_text
    R.demo_text = variant_text
    try:
        for seed in range(1, 21):
            R.test_referee_random_bus_with_faults(seed)
        R.test_referee_legal_long_low_is_not_timeout()
    finally:
        R.demo_text = keep
    return "20 seeds x 48 transactions, and the long-low test: pass"


def side_by_side(seeds=range(40), per=12):
    """Both nets on the same pins: ALARM, ERR, IDLE and HUNT equal on every clock."""
    clocks = worst = 0
    kinds = [None, "start_mid", "sda_change", "nack", "timeout"]
    for seed in seeds:
        rng = random.Random(1000 + seed)
        pa, pb = R.Player(), R.Player()
        a = Bench(demo_text("i2c_referee", TO=R.TO), cfg=CFG, peers=[pa])
        b = Bench(variant_text(TO=R.TO), cfg=CFG, peers=[pb])
        for k in range(per):
            bus = R.Bus(rng.randint(3, 14))
            bus.idle(rng.randint(5, 40))
            R.transaction(rng, bus, kinds[rng.randrange(5)])
            bus.idle(20)
            for x, pl in ((a, pa), (b, pb)):
                pl.lv, pl.i = bus.lv, 0
            for _ in range(len(bus.lv)):
                a.clock(), b.clock()
                for name in ("ERR", "IDLE", "HUNT", "ALM"):
                    assert a.marked("ref." + name) == b.marked("ref." + name), (seed, k, name, a.t)
                assert a.out >> ALARM & 1 == b.out >> ALARM & 1
            clocks += len(bus.lv)
            if a.marked("ref.ERR"):
                worst += 1
                a.token_clr("ref.ERR"), b.token_clr("ref.ERR")
                a.clock(4), b.clock(4)
        assert a.faults == 0 and b.faults == 0
    return f"{clocks} clocks, {worst} faults raised by both, never a difference"


def linked(seed=7, B=50, nbytes=60, buses=15):
    """Variant + UART sender in one image on the shipped chip, both busy."""
    text = [variant_text(TO=1000), uart_text(B)]
    a = asm.assemble_full(text, CFG)
    rows = [r for r in a.rows if r]
    rng = random.Random(seed)
    data = [rng.randrange(256) for _ in range(nbytes)]
    pl = R.Player()
    alone = Bench(variant_text(TO=1000), cfg=CFG, peers=[R.Player()])
    b = Bench(text, cfg=CFG, peers=[pl, Feeder(0, data)])
    keep, R.TO = R.TO, 1000
    kinds = [None, "start_mid", "sda_change", "nack", "timeout"]
    seen = 0
    try:
        for k in range(buses):
            bus = R.Bus(rng.randint(12, 14))
            bus.idle(40)
            R.transaction(rng, bus, kinds[k % 5])
            bus.idle(60)
            pl.lv, pl.i = bus.lv, 0
            alone.peers[0].lv, alone.peers[0].i = bus.lv, 0
            for _ in range(len(bus.lv)):
                b.clock(), alone.clock()
                assert b.out >> ALARM & 1 == alone.out >> ALARM & 1
            assert b.marked("ref.ERR") == (kinds[k % 5] is not None)
            if b.marked("ref.ERR"):
                seen += 1
                b.token_clr("ref.ERR"), alone.token_clr("ref.ERR")
                b.clock(4), alone.clock(4)
    finally:
        R.TO = keep
    b.clock(12 * B)
    tx = b.wave(UTX)
    frames = uart_decode(tx, B)
    n = len(frames)
    assert n >= 20 and [f[1] for f in frames] == data[:n] and all(f[2] == 1 for f in frames)
    t0 = frames[0][0]
    assert all(f[0] == t0 + 10 * B * i for i, f in enumerate(frames)), "frames not back to back"
    assert b.faults == 0 and alone.faults == 0
    return (f"{len(rows)} rows of {CFG.rows}, {sum(1 for r in rows if r.delay)} timed of {CFG.timed}, "
            f"{sum(p is not None for p in a.places)} places of {CFG.places}; {seen} faults caught, "
            f"{n} UART bytes back to back at {B} clocks a bit, ALARM equal to the referee alone on every clock")


def fits_original():
    try:
        asm.assemble([demo_text("i2c_referee"), uart_text(50)], CFG)
        return "fits"
    except asm.AsmError as e:
        return str(e)


def check(text, name, cfg):
    rep = check_text(text, cfg, name=name)
    v = {r.prop: r.verdict for r in rep.results}
    return f"complete={rep.info['complete']} states={rep.info['states']} " + ", ".join(f"{k}: {x}" for k, x in v.items())


if __name__ == "__main__":
    print("size (places, rows, timed, counters, channels)")
    print("  38 rows", size(demo_text("i2c_referee"), CFG))
    print("  36 rows", size(variant_text(), CFG))
    print("38-row net + uart_tx on feat-safe:", fits_original())
    print("tests of the 38-row net on the 36-row net:", old_tests_on_variant())
    print("side by side:", side_by_side())
    pncheck(variant_text(), SPEC, "i2c_referee_36", home="FAIL")       # as the 38-row net's own test
    print("pncheck, 36-row net:", check(variant_text(), "i2c_referee_36", SPEC))
    print("pncheck, 38-row net:", check(demo_text("i2c_referee"), "i2c_referee", SPEC))
    print("pncheck, 36-row net + uart:", check([variant_text(), uart_text(50)], "ref36+uart", CFG))
    print("linked run:", linked())
