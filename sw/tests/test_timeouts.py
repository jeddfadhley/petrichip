"""Wait timeouts as a net idiom: nets/i2c_timeout.pn (stuck bus) and
nets/modbus_rx.pn (the silence that ends a frame). One token, two rows: the guarded row
takes it if the world moves, a timed row takes it if it does not. On the model,
with the sizes of `spec` and of the finished chip (`feat-safe`). Every limit is
checked to the clock."""

import random

import pytest

from petri import SPEC, TT4X2, asm
from petri.config import FEAT_SAFE
from petri.pncheck import check_text
from test_demos_util import size
from test_nets import Bench, Drainer, I2cTarget, UartSender, net_text

SCL, SDA = 0, 1
Q, TO = 8, 700
SIZES = [pytest.param(SPEC, id="spec"), pytest.param(FEAT_SAFE, id="feat-safe")]
RELEASE = {"RISE": "SET -> RISE", "ARISE": "ASET -> ARISE", "P2": "P1 -> P2"}


class Stuck:
    """When the controller releases SCL into `place` for the nth time (from
    0), keeps SCL low for `k` more clocks. `released` is the edge it did."""

    def __init__(self, place, k, nth=0):
        self.place, self.k, self.nth = place, k, nth
        self.released, self.n = None, 0

    def tick(self, b):
        if b.fired and b.fired[-1] >> b.row(RELEASE[self.place]) & 1:
            if self.n == self.nth:
                self.released = b.t - 1
            self.n += 1
        if self.released is not None and b.t <= self.released + self.k:
            return {SCL: 0}


def i2c(cfg, *peers):
    tgt = I2cTarget(SCL, SDA, 0x42, random.Random(1), 1, 0.0)
    return Bench(net_text("i2c_timeout", Q=Q, TO=TO), cfg, peers=[tgt, *peers]), tgt


def send(b, msg):
    b.push(1, msg)


def recovers(b, tgt):
    """After the host clears TOUT the next transaction works."""
    assert b.tx_len(1) == 0                                 # queue drained
    assert b.oe & 3 == 0                                    # both lines released
    b.token_clr("i2c_timeout.TOUT")
    n, msg = tgt.stops, [0x84, 0x31, 0xC7]
    send(b, msg)
    b.until(lambda: tgt.stops > n and b.marked("i2c_timeout.IDLE"), 200 * Q * 3)
    assert tgt.trans[-1] == msg and not b.marked("i2c_timeout.TOUT")
    assert b.faults == 0


@pytest.mark.parametrize("cfg", SIZES)
@pytest.mark.parametrize("place,nth", [("RISE", 3), ("ARISE", 1), ("P2", 0)])
def test_i2c_scl_stuck_low(cfg, place, nth):
    st = Stuck(place, 3 * TO, nth)
    b, tgt = i2c(cfg, st)
    send(b, [0x84, 0x11, 0x22])
    b.until(lambda: b.marked("i2c_timeout.TOUT"), 200 * Q * 3 + TO)
    # exactly TO clocks after the controller let go of SCL
    assert b.fire_times(f": {place} -> IDLE TOUT") == [st.released + TO]
    b.clock(3 * TO)                                         # the bus comes back
    assert b.marked("i2c_timeout.TOUT")                     # sticky
    if place == "ARISE":
        # the target is still driving its ACK, waiting for SCL to fall: SDA is
        # stuck, so TOUT comes back until the target gives up by itself
        assert tgt.sda_low
        b.token_clr("i2c_timeout.TOUT")
        b.clock(TO + 2)
        assert b.marked("i2c_timeout.TOUT")
        tgt.sda_low, tgt.cur, tgt.phase = False, None, "data"
        b.clock(5)
    recovers(b, tgt)


@pytest.mark.parametrize("cfg", SIZES)
def test_i2c_longest_legal_stretch(cfg):
    """SCL held low TO - 3 clocks past the release is still a stretch; one
    clock more is a timeout (the synchroniser takes 2)."""
    msg = [0x84, 0x5C]
    for k, out in ((TO - 3, False), (TO - 2, True)):
        b, tgt = i2c(cfg, Stuck("RISE", k, 9))
        send(b, msg)
        b.until(lambda: b.marked("i2c_timeout.TOUT") or tgt.stops, 200 * Q * 2 + 2 * TO)
        assert b.marked("i2c_timeout.TOUT") == out, k
        assert out or tgt.trans == [msg]


@pytest.mark.parametrize("cfg", SIZES)
def test_i2c_sda_stuck_low(cfg):
    """A target that holds SDA low while the bus is idle."""
    class Hold:
        t0, t1 = 1000, 1000 + 4 * TO

        def tick(self, b):
            return {SDA: 0} if self.t0 <= b.t < self.t1 else None
    b, tgt = i2c(cfg, Hold())
    b.clock(Hold.t0 + TO + 10)
    assert b.fire_times(": IDLE -> IDLE TOUT") == [Hold.t0 + TO + 1]
    send(b, [0x84, 0x11])                                   # queued into a stuck bus
    b.clock(4 * TO)
    assert tgt.trans in ([], [[]])                          # nothing sent
    recovers(b, tgt)


@pytest.mark.parametrize("cfg", SIZES)
def test_i2c_nack_then_stuck(cfg):
    """ERR and TOUT together: both drain rows load the same channel at once."""
    b, tgt = i2c(cfg, Stuck("P2", 2 * TO))
    send(b, [0x90, 1, 2])                                   # nobody at this address
    b.until(lambda: b.marked("i2c_timeout.TOUT"), 200 * Q * 3 + TO)
    assert b.marked("i2c_timeout.ERR")
    send(b, [3, 4, 5, 6])
    b.clock(2 * TO)
    b.token_clr("i2c_timeout.ERR")
    recovers(b, tgt)


# ------------------------------------------------------------ Modbus RTU

def modbus(cfg, B, chars):
    """chars: [(byte, silence after the 11-bit character, in clocks), ...].
    Returns (bench, bytes, [(cycle EOF moved, bytes so far)], character ends)."""
    script = [("idle", 2 * B)]
    for x, quiet in chars:
        script += [("frame", x, 1, 0.0), ("idle", B + quiet)]   # B: second stop bit
    snd, dr = UartSender(9, B, script), Drainer(0)
    b = Bench(net_text("modbus_rx", B=B, GAP=GAP), cfg, peers=[snd, dr])
    marks, last = [], 0
    while b.t < len(snd.levels):
        b.clock()
        if b.wire[-1] >> 8 & 1 != last:
            last ^= 1
            marks.append((b.t - 1, len(dr.got)))
    assert b.faults == 0
    return b, dr.got, marks, [s + 11 * B for s in snd.frame_starts]


GAP = "55*B/2"          # the file's rule up to 19,200 baud: 2.5 characters


def gap(B):
    return 55 * B // 2


@pytest.mark.parametrize("cfg", SIZES)
@pytest.mark.parametrize("seed", [1, 2])
def test_modbus_random_frames(cfg, seed):
    B, rng = 32, random.Random(seed)
    G = gap(B)
    frames, chars = [], []
    for _ in range(5):
        f = [rng.randrange(256) for _ in range(rng.randint(1, 6))]
        frames.append(f)
        chars += [(x, rng.choice([0, 0, rng.randint(1, G - 8)])) for x in f[:-1]]
        chars.append((f[-1], G + rng.randint(8, 2 * G)))
    b, got, marks, ends = modbus(cfg, B, chars)
    assert got == sum(frames, [])
    cuts = [0] + [n for _, n in marks]
    assert [got[i:j] for i, j in zip(cuts, cuts[1:])] == frames
    # EOF moves exactly GAP + 4 clocks after the last character
    last = [sum(map(len, frames[:k + 1])) - 1 for k in range(len(frames))]
    assert [t for t, _ in marks] == [ends[i] + G + 4 for i in last]


@pytest.mark.parametrize("cfg", SIZES)
def test_modbus_gap_boundary(cfg):
    """A silence of GAP + 1 clocks still joins two characters, GAP + 2 splits
    them. Neither loses the second one."""
    B = 32
    for extra, n in ((1, 1), (2, 2)):
        _, got, marks, _ = modbus(cfg, B, [(0xA5, gap(B) + extra), (0x00, 2 * gap(B))])
        assert got == [0xA5, 0x00] and len(marks) == n, extra


@pytest.mark.parametrize("cfg", SIZES)
def test_modbus_glitch_and_bad_stop(cfg):
    """A glitch between frames ends nothing; inside the gap it restarts the
    count; a bad stop bit drops the byte and marks FRAME_ERR."""
    B = 32
    G = gap(B)
    script = [("idle", 2 * B), ("glitch", 3), ("idle", 2 * G),
              ("frame", 0x11, 1, 0.0), ("idle", B + G // 2), ("glitch", 5), ("idle", G - 8),
              ("frame", 0x22, 0, 0.0), ("idle", 3 * G)]
    snd, dr = UartSender(9, B, script), Drainer(0)
    b = Bench(net_text("modbus_rx", B=B, GAP=GAP), cfg, peers=[snd, dr])
    b.clock(len(snd.levels))
    eof = b.wave(8)
    assert sum(x != y for x, y in zip(eof, eof[1:])) == 1
    assert dr.got == [0x11] and b.marked("modbus_rx.FRAME_ERR") and b.faults == 0


def test_modbus_19200_baud_fits():
    """GAP and WAIT at 19200 baud and 50 MHz: two delays of about 37,800
    clocks, which one 16-bit delay could not hold. 9600 needs a third place."""
    a = asm.assemble_full(net_text("modbus_rx", B=2604, GAP=GAP), SPEC)
    d = sorted(r.delay for r in a.rows if r)
    assert d[-1] < 65536 < sum(d[-2:])
    with pytest.raises(asm.AsmError, match="does not fit"):
        asm.assemble(net_text("modbus_rx", B=5208, GAP=GAP), SPEC)


# ------------------------------------------------------------ static checks

@pytest.mark.parametrize("name", ["i2c_timeout", "modbus_rx"])
def test_pncheck(name):
    rep = check_text(net_text(name), SPEC, name=name)
    assert rep.info["complete"]
    for p in ("1-safety", "pin-driver exclusion", "counter-action exclusion", "channel-action exclusion", "deadlock"):
        assert rep.verdict(p) == "PASS", rep.text()
    mx = [r for r in rep.results if r.prop.startswith("mutex")]
    assert mx and all(r.verdict == "PASS" for r in mx)
    assert rep.verdict("home-state") == "FAIL"              # sticky flags wait for the host


def test_sizes():
    assert size(net_text("i2c_timeout"), SPEC) == (14, 21, 17, 1, 1)
    assert size(net_text("modbus_rx"), SPEC) == (8, 14, 6, 1, 1)
    asm.assemble(net_text("modbus_rx"), TT4X2)
