"""Protocol net library (nets/*.pn) on the Python model, against reference
peers written here, plus pncheck on every net.

Bench model of the board, per clock t:
  * peers see the chip's pin drives for cycle t (set by edge t-1) and the
    wire levels of earlier cycles, and return the levels they drive;
  * engine pins 0-7 are wired-AND buses with a pull-up (open drain works),
    pins 8-14 outputs are the chip's uo_out, inputs 8-15 are ui_in (driven
    only by peers, default 0);
  * the levels of cycle t are the model's pins_in for edge t.
Timing checks are exact in clocks; the constants they use are derived in
nets/README.md.
"""

import os
import random
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from petri import Config, Model, SPEC, asm, regmap  # noqa: E402
from petri.pncheck import check_text  # noqa: E402

NETS = os.path.join(os.path.dirname(__file__), "..", "..", "nets")
CFG4 = Config(channels=4, name="spec-4ch")   # four.pn needs 4 channels


def net_text(name, **consts):
    with open(os.path.join(NETS, name + ".pn")) as f:
        t = f.read()
    for k, v in consts.items():
        t, n = re.subn(rf"^const {k} = .*$", f"const {k} = {v}", t, flags=re.M)
        assert n == 1, k
    return t


# ------------------------------------------------------------------ bench

class Bench:
    def __init__(self, text, cfg=SPEC, peers=()):
        self.cfg = cfg
        self.a = asm.assemble_full(text, cfg)
        self.m = Model(cfg)
        self.m.load(self.a.words)
        self.rm = regmap(cfg)
        self.peers = list(peers)
        self.out, self.oe = self.m.pin_out, self.m.pin_oe
        self.t = 0
        self.wire = []      # per cycle: observed levels, bits 0-7 bus, 8-14 uo_out
        self.inp = []       # per cycle: pins_in fed to the model
        self.fired = []     # per edge: fired row mask
        self.oe_hist = []   # per cycle: chip output enables
        self.faults = 0

    # symbols
    def place(self, name):
        return self.a.symbols["places"].index(name)

    def marked(self, name):
        return bool(self.m.marking >> self.place(name) & 1)

    def row(self, name, nth=None):
        """Slot of the row whose name ends with `name`, e.g. 'BITS -> BITS';
        `nth` picks among same-named rows in source order."""
        hits = [i for i, n in enumerate(self.a.symbols["rows"]) if n and n.endswith(name)]
        if nth is not None:
            return hits[nth]
        assert len(hits) == 1, (name, hits)
        return hits[0]

    def fire_times(self, name, nth=None):
        s = self.row(name, nth)
        return [t for t, f in enumerate(self.fired) if f >> s & 1]

    # host
    def push(self, ch, data):
        for b in data:
            self.m.reg_write(self.rm["CHAN"] + 2 * ch + 1, b)

    def token_clr(self, name):
        p = self.place(name)
        self.m.reg_write(self.rm["TOKEN_CLR"] + p // 16, 1 << (p % 16))

    def tx_len(self, ch):
        return len(self.m.chans[ch].tx)

    def rx_take(self, ch):
        rx = self.m.chans[ch].rx
        got = list(rx)
        rx.clear()
        return got

    # pins
    def drive(self, p):
        """Chip drive of pin p in this cycle: 0, 1 or None (released)."""
        if p >= 8:
            return self.out >> p & 1
        return (self.out >> p & 1) if self.oe >> p & 1 else None

    def level(self, p, back=1):
        """Observed level of pin p `back` cycles ago (1 = last cycle)."""
        if len(self.wire) < back:
            return 1 if p < 8 else (self.out >> p & 1)
        return self.wire[-back] >> p & 1

    def clock(self, n=1):
        for _ in range(n):
            drives = {}
            for peer in self.peers:
                for p, v in (peer.tick(self) or {}).items():
                    drives.setdefault(p, []).append(v)
            wire = inp = 0
            for p in range(16):
                vs = drives.get(p, [])
                if p < 8:
                    d = self.drive(p)
                    lv = 0 if (d == 0 or 0 in vs) else 1
                    wire |= lv << p
                    inp |= lv << p
                else:
                    if p < 15:
                        wire |= (self.out >> p & 1) << p
                    inp |= (1 if 1 in vs and 0 not in vs else 0) << p
            self.wire.append(wire)
            self.inp.append(inp)
            self.oe_hist.append(self.oe)
            r = self.m.step(inp)
            self.out, self.oe = r.pins_out, r.oe
            self.fired.append(r.fired)
            self.faults |= r.faults
            self.t += 1

    def until(self, cond, limit):
        for _ in range(limit):
            if cond():
                return
            self.clock()
        raise AssertionError(f"timeout after {limit} clocks at t={self.t}")

    def wave(self, p, src="wire"):
        return [w >> p & 1 for w in getattr(self, src)]


def runs(levels):
    """Run-length encode: [(level, start, length), ...]."""
    out, s = [], 0
    for i in range(1, len(levels) + 1):
        if i == len(levels) or levels[i] != levels[s]:
            out.append((levels[s], s, i - s))
            s = i
    return out


# ------------------------------------------------------------------ peers

class Feeder:
    """Host: keeps channel `ch`'s TX FIFO topped up from `data`."""

    def __init__(self, ch, data, low=3):
        self.ch, self.data, self.low = ch, list(data), low

    def tick(self, b):
        if self.data and b.tx_len(self.ch) < self.low:
            b.push(self.ch, [self.data.pop(0)])


class Drainer:
    """Host: empties channel `ch`'s RX FIFO every clock into `got`."""

    def __init__(self, ch):
        self.ch, self.got = ch, []

    def tick(self, b):
        self.got += b.rx_take(self.ch)


def uart_decode(levels, B):
    """Reference UART receiver: find a falling edge, sample mid-bit.
    Returns [(t_fall, byte, stop_bit)]."""
    frames, t = [], 1
    while t < len(levels):
        if levels[t - 1] == 1 and levels[t] == 0:
            mids = [t + B // 2 + k * B for k in range(10)]
            if mids[-1] >= len(levels):
                break
            bits = [levels[m] for m in mids]
            assert bits[0] == 0, f"start bit not low at mid-bit, t={t}"
            frames.append((t, sum(bits[1 + i] << i for i in range(8)), bits[9]))
            t = mids[-1]
        t += 1
    return frames


class UartSender:
    """Reference UART transmitter on input pin `pin`: a script of
    (kind, ...) events, rendered to one level per clock."""

    def __init__(self, pin, B, script):
        self.pin = pin
        lv = [1] * 3
        self.frame_starts = []
        for ev in script:
            if ev[0] == "idle":
                lv += [1] * ev[1]
            elif ev[0] == "glitch":
                lv += [0] * ev[1]
            elif ev[0] == "frame":
                _, byte, stop, err = ev       # err: fractional bit-rate error
                bits = [0] + [byte >> i & 1 for i in range(8)] + [stop]
                self.frame_starts.append(len(lv))
                Bt = B * (1 + err)
                edges = [round(k * Bt) for k in range(11)]
                for k in range(10):
                    lv += [bits[k]] * (edges[k + 1] - edges[k])
                if not stop:
                    lv += [1] * B
        self.levels = lv

    def tick(self, b):
        return {self.pin: self.levels[b.t] if b.t < len(self.levels) else 1}


class SpiDevice:
    """Reference SPI mode 0 device (zero latency): samples MOSI on SCK rise,
    shifts MISO on SCK fall, presents the reply's MSB on CS_N fall."""

    def __init__(self, sck, mosi, miso, cs, replies):
        self.p = (sck, mosi, miso, cs)
        self.replies = list(replies)
        self.got, self.rx, self.n = [], 0, 0
        self.cur, self.idx = 0, 0
        self.last = None
        self.miso = 1

    def _load(self):
        # peek; the reply is consumed at the byte's first SCK rise, so a
        # prefetch after the last byte of a transfer is not lost
        self.cur = self.replies[0] if self.replies else 0xFF
        self.idx = 0

    def tick(self, b):
        sck, mosi, miso, cs = self.p
        now = (b.drive(sck), b.drive(cs))
        if self.last is not None:
            (psck, pcs) = self.last
            if pcs == 1 and now[1] == 0:
                self._load(); self.n = 0; self.rx = 0
            elif now[1] == 0 and psck == 0 and now[0] == 1:
                self.rx = (self.rx << 1 | b.drive(mosi)) & 0xFF
                self.n += 1
                if self.n == 1 and self.replies:
                    self.replies.pop(0)
                if self.n == 8:
                    self.got.append(self.rx); self.n = 0
            elif now[1] == 0 and psck == 1 and now[0] == 0:
                if self.n == 0:
                    self._load()
                else:
                    self.idx += 1
        self.last = now
        self.miso = self.cur >> (7 - self.idx) & 1 if now[1] == 0 else 1
        return {miso: self.miso}


class I2cTarget:
    """Reference I2C target with clock stretching. Reacts one clock late (it
    sees last cycle's wire). ACKs the address `addr` and each data byte
    unless `nack_at` (byte index in the transaction) says otherwise; after
    every SCL fall it may hold SCL low for a random number of clocks."""

    def __init__(self, scl, sda, addr, rng, stretch_max, stretch_p=0.5):
        self.scl, self.sda, self.addr = scl, sda, addr
        self.rng, self.smax, self.sp = rng, stretch_max, stretch_p
        self.nack_at = None
        self.trans, self.cur = [], None
        self.bits = self.byte = 0
        self.phase = "data"       # or "ack"
        self.sda_low = False
        self.hold_until = -1
        self.holds = {}           # fall cycle -> extra hold length k
        self.starts = self.stops = 0

    def tick(self, b):
        if b.t >= 2:
            c1, c0 = b.level(self.scl, 2), b.level(self.scl, 1)
            d1, d0 = b.level(self.sda, 2), b.level(self.sda, 1)
            tf = b.t - 1                      # cycle of the edge
            if c1 and c0 and d1 and not d0:
                self.starts += 1
                self.cur, self.bits, self.byte, self.phase = [], 0, 0, "data"
            elif c1 and c0 and not d1 and d0:
                self.stops += 1
                if self.cur is not None:
                    self.trans.append(self.cur)
                self.cur = None
            elif self.cur is not None and not c1 and c0 and self.phase == "data":
                self.byte = (self.byte << 1 | d0) & 0xFF
                self.bits += 1
            elif self.cur is not None and c1 and not c0:
                if self.phase == "data" and self.bits == 8:
                    self.cur.append(self.byte)
                    i = len(self.cur) - 1
                    ack = (self.byte >> 1 == self.addr) if i == 0 else True
                    if self.nack_at == i:
                        ack = False
                    self.sda_low = ack
                    self.phase = "ack"
                elif self.phase == "ack":
                    self.sda_low = False
                    self.phase, self.bits, self.byte = "data", 0, 0
                if self.rng.random() < self.sp:
                    k = self.rng.randint(1, self.smax)
                    self.hold_until = b.t + k
                    self.holds[tf] = k
        d = {}
        if b.t < self.hold_until:
            d[self.scl] = 0
        if self.sda_low:
            d[self.sda] = 0
        return d


# ------------------------------------------------------------------ UART TX

@pytest.mark.parametrize("B,n,seed", [(16, 40, 1), (23, 25, 2), (434, 3, 3)])
def test_uart_tx(B, n, seed):
    rng = random.Random(seed)
    data = [rng.randrange(256) for _ in range(n)]
    b = Bench(net_text("uart_tx", B=B), peers=[Feeder(0, data)])
    b.clock(10 * B * n + 4 * B)
    tx = b.wave(8)
    frames = uart_decode(tx, B)
    assert [f[1] for f in frames] == data
    assert all(f[2] == 1 for f in frames)
    # exact waveform: frames back to back, every edge on the B grid
    t0 = frames[0][0]
    exp = []
    for byte in data:
        exp += sum(([bit] * B for bit in [0] + [byte >> i & 1 for i in range(8)] + [1]), [])
    assert tx[t0:t0 + len(exp)] == exp
    assert set(tx[t0 + len(exp):]) == {1}
    assert b.faults == 0


# ------------------------------------------------------------------ UART RX

def rx_script(rng, B, n, glitches=True, errs=True):
    script, good, bad = [], [], 0
    for _ in range(n):
        script.append(("idle", rng.randint(B, 3 * B)))
        if glitches and rng.random() < 0.3:
            script.append(("glitch", rng.randint(1, B // 2 - 2)))
            script.append(("idle", rng.randint(B, 2 * B)))
        byte = rng.randrange(256)
        stop = 0 if errs and rng.random() < 0.15 else 1
        script.append(("frame", byte, stop, rng.uniform(-0.02, 0.02)))
        if stop:
            good.append(byte)
        else:
            bad += 1
    script.append(("idle", 3 * B))
    return script, good, bad


@pytest.mark.parametrize("B,seed", [(16, 1), (20, 2), (31, 3), (16, 4)])
def test_uart_rx_random(B, seed):
    rng = random.Random(seed)
    script, good, bad = rx_script(rng, B, 30)
    snd = UartSender(9, B, script)
    b = Bench(net_text("uart_rx", B=B), peers=[snd])
    got = []
    while b.t < len(snd.levels) + 2 * B:
        b.clock()
        got += b.rx_take(0)
    assert got == good
    assert b.marked("uart_rx.FRAME_ERR") == (bad > 0)
    assert b.marked("uart_rx.IDLE") and b.faults == 0


@pytest.mark.parametrize("B", [16, 434])
def test_uart_rx_samples_mid_bit(B):
    """Exact: with no rate error, data bit k is sampled (pins_in index) at
    fall + B/2 + k*B, k = 1..8, and the stop bit one clock after its middle."""
    rng = random.Random(B)
    data = [rng.randrange(256) for _ in range(3)]
    script = sum(([("idle", 2 * B), ("frame", d, 1, 0.0)] for d in data), []) + [("idle", 2 * B)]
    snd = UartSender(9, B, script)
    b = Bench(net_text("uart_rx", B=B), peers=[snd])
    b.clock(len(snd.levels))
    assert b.rx_take(0) == data
    falls = snd.frame_starts
    shifts = b.fire_times("BITS -> BITS")
    stops = b.fire_times("STOPW -> IDLE", 0)    # the push row
    # the synchroniser: a row firing at edge e reads pins_in of edge e-2
    samples = [e - 2 for e in shifts]
    exp = [f + B // 2 + k * B for f in falls for k in range(1, 9)]
    assert samples == exp
    # the stop check is the immediate row one edge after BITS -> STOPW, so
    # the stop bit is sampled at fall + B/2 + 9B + 1
    stopw = b.fire_times("BITS -> STOPW")
    assert [s - 2 for s in stopw] == [f + B // 2 + 9 * B for f in falls]
    assert [s - 2 for s in stops] == [f + B // 2 + 9 * B + 1 for f in falls]


def test_uart_rx_glitch_and_frame_error():
    B = 20
    script = [("idle", 2 * B), ("glitch", B // 2 - 2), ("idle", 2 * B),
              ("frame", 0x5A, 0, 0.0), ("idle", 2 * B), ("frame", 0xC3, 1, 0.0),
              ("idle", 2 * B), ("frame", 0x11, 0, 0.0), ("idle", 2 * B)]
    snd = UartSender(9, B, script)
    b = Bench(net_text("uart_rx", B=B), peers=[snd])
    b.clock(len(snd.levels))
    assert b.rx_take(0) == [0xC3]
    assert b.marked("uart_rx.FRAME_ERR") and b.marked("uart_rx.IDLE")
    assert len(b.fire_times("START -> IDLE")) == 1          # the glitch
    assert b.faults == 0                                     # second error absorbed
    # threshold: a B/2 pulse is a glitch, B/2 + 1 is a start bit
    for g, start in ((B // 2, 0), (B // 2 + 1, 1)):
        snd2 = UartSender(9, B, [("idle", 2 * B), ("glitch", g), ("idle", 12 * B)])
        b2 = Bench(net_text("uart_rx", B=B), peers=[snd2])
        b2.clock(len(snd2.levels))
        assert len(b2.fire_times("START -> BITS")) == start
        assert len(b2.fire_times("START -> IDLE")) == 1 - start


# ------------------------------------------------------------------ SPI controller

@pytest.mark.parametrize("H,seed", [(4, 1), (5, 2), (8, 3), (13, 4)])
def test_spi_ctrl(H, seed):
    rng = random.Random(seed)
    msgs = [[rng.randrange(256) for _ in range(rng.randint(1, 8))] for _ in range(5)]
    replies = [[rng.randrange(256) for _ in m] for m in msgs]
    dev = SpiDevice(10, 11, 15, 12, sum(replies, []))
    b = Bench(net_text("spi_ctrl", H=H), peers=[dev])
    got = []
    for m in msgs:
        b.push(0, m)
        b.clock(2)
        b.until(lambda: b.marked("spi_ctrl.IDLE") and b.tx_len(0) == 0, 40 * H * len(m) + 50)
        b.clock(rng.randint(1, 30))
        got.append(b.rx_take(0))
    assert dev.got == sum(msgs, [])
    assert got == replies
    assert b.faults == 0

    sck, mosi, cs = b.wave(10), b.wave(11), b.wave(12)
    for lv, s, n in runs(cs):
        if lv:
            continue
        seg = sck[s:s + n + 1]
        r = runs(seg)
        assert r[0][0] == 0 and r[0][2] == H + 1                 # CS_N low to first rise
        assert r[-1][0] == 0 and r[-1][2] == 2                  # last fall to CS_N high (+1 for the slice)
        highs = [x[2] for x in r if x[0] == 1]
        lows = [x[2] for x in r[1:-1] if x[0] == 0]
        assert set(highs) == {H}
        nbytes = len(highs) // 8
        assert len(highs) == 8 * nbytes
        assert lows == ([H] * 7 + [H + 2]) * (nbytes - 1) + [H] * 7   # gap two clocks longer
        # mode 0: MOSI is stable for the whole SCK-high time
        for lv2, s2, n2 in runs(seg):
            if lv2:
                assert len(set(mosi[s + s2 - 1:s + s2 + n2])) == 1


# ------------------------------------------------------------------ SPI device

class SpiController:
    """Reference SPI mode 0 controller on inputs DSCK=10, DMOSI=11, DCS_N=15;
    samples the chip's DMISO (pin 2) in the cycle before each SCK rise."""

    def __init__(self, rng, transfers, half):
        self.lv = []          # (cs, sck, mosi) per cycle
        self.sample_at = []   # cycles at which MISO is sampled
        self.cs_high = []     # cycles with CS_N high, after a settle time
        lv = [(1, 0, 0)] * 6
        for t in transfers:
            h = half
            lv += [(1, 0, 0)] * rng.randint(6, 20)
            self.cs_high.append(len(lv) - 1)
            lv += [(0, 0, 0)] * h
            for byte in t:
                for i in range(8):
                    bit = byte >> (7 - i) & 1
                    lv[-1] = (0, 0, bit)                # MOSI changes with the fall
                    self.sample_at.append(len(lv) - 1)
                    lv += [(0, 1, bit)] * h
                    lv += [(0, 0, bit)] * h
            lv += [(0, 0, 0)] * h
        lv += [(1, 0, 0)] * 20
        self.cs_high.append(len(lv) - 1)
        self.levels = lv
        self.got = []

    def tick(self, b):
        if b.t in self.sample_at_set:
            self.got.append(b.wire[-1] >> 2 & 1 if b.wire else 1)
        cs, sck, mosi = self.levels[b.t] if b.t < len(self.levels) else (1, 0, 0)
        return {15: cs, 10: sck, 11: mosi}

    def prepare(self):
        # sample the wire of cycle s (the last low cycle) when ticking cycle s+1
        self.sample_at_set = {s + 1 for s in self.sample_at}


@pytest.mark.parametrize("half,seed", [(6, 1), (8, 2), (12, 3)])
def test_spi_dev(half, seed):
    rng = random.Random(seed)
    transfers = [[rng.randrange(256) for _ in range(rng.randint(1, 4))] for _ in range(6)]
    replies = [[rng.randrange(256) for _ in t] for t in transfers]
    replies[3] = []                         # FIFO empty: device echoes its last byte
    ctl = SpiController(rng, transfers, half)
    ctl.prepare()
    drain = Drainer(0)
    b = Bench(net_text("spi_dev"), peers=[ctl, drain])
    expect = []
    last = 0
    for t, rep in zip(transfers, replies):
        for i, byte in enumerate(t):
            if rep:
                expect.append(rep[i])
            else:
                expect.append(last if i == 0 else t[i - 1])
            last = byte
    # host: queue each transfer's replies before it starts (CS_N high time)
    starts = [s + 1 for lv, s, n in runs([x[0] for x in ctl.levels]) if lv == 0]
    for k, st in enumerate(starts):
        b.clock(st - 4 - b.t)
        assert b.m.chans[0].tx == []
        b.push(0, replies[k])
    b.clock(len(ctl.levels) - b.t)
    assert drain.got == sum(transfers, [])
    bits = [sum(ctl.got[8 * i + j] << (7 - j) for j in range(8)) for i in range(len(ctl.got) // 8)]
    assert bits == expect
    # MISO released while CS_N is high (end of each idle gap)
    assert all(b.oe_hist[c] >> 2 & 1 == 0 for c in ctl.cs_high)
    assert b.faults == 0


# ------------------------------------------------------------------ I2C controller

def i2c_run(Q, seed, ntrans=6, stretch=True, nacks=True):
    rng = random.Random(seed)
    addr = rng.randrange(8, 120)
    tgt = I2cTarget(0, 1, addr, rng, stretch_max=4 * Q if stretch else 1,
                    stretch_p=0.5 if stretch else 0.0)
    b = Bench(net_text("i2c_ctrl", Q=Q), peers=[tgt])
    expect, errs = [], []
    for k in range(ntrans):
        a = addr if (not nacks or rng.random() > 0.2) else (addr + 1) % 128
        data = [rng.randrange(256) for _ in range(rng.randint(1, 7))]
        msg = [a << 1] + data
        tgt.nack_at = rng.randrange(1, len(msg)) if nacks and rng.random() < 0.25 else None
        if a != addr:
            n = 1
        elif tgt.nack_at is not None:
            n = tgt.nack_at + 1
        else:
            n = len(msg)
        expect.append(msg[:n])
        nacked = n < len(msg) or a != addr or (tgt.nack_at == len(msg) - 1)
        b.push(0, msg)
        b.clock(2)
        b.until(lambda: tgt.stops == k + 1 and b.tx_len(0) == 0 and
                (b.marked("i2c_ctrl.IDLE") or b.marked("i2c_ctrl.ERR")), 200 * Q * len(msg))
        b.clock(4 * Q)
        errs.append(b.marked("i2c_ctrl.ERR"))
        assert errs[-1] == nacked
        if errs[-1]:
            b.token_clr("i2c_ctrl.ERR")
            b.clock(2)
    return b, tgt, expect


@pytest.mark.parametrize("Q,seed", [(4, 1), (8, 2), (8, 3), (13, 4)])
def test_i2c_ctrl(Q, seed):
    b, tgt, expect = i2c_run(Q, seed)
    assert tgt.trans == expect
    assert tgt.starts == tgt.stops == len(expect)
    assert b.faults == 0
    scl, sda = b.wave(0), b.wave(1)
    # SDA changes only while SCL is low, except START and STOP
    events = 0
    for t in range(1, len(sda)):
        if sda[t] != sda[t - 1] and scl[t] and scl[t - 1]:
            events += 1
    assert events == 2 * len(expect)
    # SCL timing, exact: high = 2Q + 2 (synchroniser), low = max(base, hold + 1)
    # with base 2Q, or 2Q + 1 before a byte's first bit (the reload hop);
    # the target holds SCL from the clock after the fall for k clocks
    r = runs(scl)
    for lv, s, n in r[1:-1]:
        if lv:
            if len(set(sda[s:s + n])) > 1:
                continue                                    # holds a START or STOP
            assert n == 2 * Q + 2, (s, n)
        else:
            k = tgt.holds.get(s, 0)
            assert n in (max(2 * Q, k + 1), max(2 * Q + 1, k + 1)), (s, n, k)


def test_i2c_ctrl_no_stretch_exact():
    """No stretching, all ACK: every in-byte SCL low is exactly 2Q, every
    high exactly 2Q + 2, SDA data set Q clocks after SCL falls."""
    Q = 6
    b, tgt, expect = i2c_run(Q, 7, ntrans=3, stretch=False, nacks=False)
    assert tgt.trans == expect
    scl, sda = b.wave(0), b.wave(1)
    starts = [t for t in range(1, len(sda)) if scl[t] and scl[t - 1] and sda[t - 1] and not sda[t]]
    stops = [t for t in range(1, len(sda)) if scl[t] and scl[t - 1] and not sda[t - 1] and sda[t]]
    for st, sp in zip(starts, stops):
        r = runs(scl[st:sp])
        assert r[0][2] == 2 * Q                               # START hold
        highs = [n for lv, s, n in r[1:] if lv]
        lows = [n for lv, s, n in r[1:] if not lv]
        nbytes = len(highs) // 9
        assert set(highs[:-1]) == {2 * Q + 2}                 # last high runs into STOP
        assert lows == [2 * Q] * 9 + ([2 * Q + 1] + [2 * Q] * 8) * (nbytes - 1) + [2 * Q]
        assert r[-1][0] == 1 and sp - (st + r[-1][1]) == 2 * Q + 2  # STOP setup
        # SDA moves Q clocks after an SCL fall (Q + 1 for a byte's first bit;
        # 1 = the target releasing its ACK, one clock late)
        for lv, s, n in r[1:]:
            if not lv:
                ch = [i for i in range(1, n) if sda[st + s + i] != sda[st + s + i - 1]]
                assert all(i in (1, Q, Q + 1) for i in ch), (s, ch)


def test_i2c_ctrl_100khz():
    b, tgt, expect = i2c_run(125, 11, ntrans=2, stretch=True, nacks=True)
    assert tgt.trans == expect and b.faults == 0


# ------------------------------------------------------------------ WS2812

@pytest.mark.parametrize("seed", [1, 2])
def test_ws2812(seed):
    rng = random.Random(seed)
    frames = [[rng.randrange(256) for _ in range(3 * rng.randint(1, 4))] for _ in range(2)]
    b = Bench(net_text("ws2812", TRST=2000))
    feed = Feeder(0, [])
    b.peers.append(feed)
    for f in frames:
        feed.data = list(f)
        b.until(lambda: b.marked("ws2812.RST"), 70 * 8 * len(f) + 200)
        b.until(lambda: b.marked("ws2812.IDLE"), 2100)
        b.clock(50)
    assert b.faults == 0
    r = runs(b.wave(8))
    decoded, cur = [], []
    highs = [(s, n) for lv, s, n in r if lv]
    i = 0
    for f in frames:
        bits = []
        for j in range(8 * len(f)):
            s, n = highs[i + j]
            assert n in (20, 40)
            bits.append(n == 40)
            if j + 1 < 8 * len(f):
                period = highs[i + j + 1][0] - s
                assert period == (64 if (j + 1) % 8 == 0 else 63), (j, period)
        # reset after the frame: low for at least TRST
        end = highs[i + 8 * len(f) - 1]
        nxt = highs[i + 8 * len(f)][0] if i + 8 * len(f) < len(highs) else len(b.wire)
        assert nxt - (end[0] + end[1]) >= 2000
        i += 8 * len(f)
        decoded.append([sum(bits[8 * k + m] << (7 - m) for m in range(8)) for k in range(len(f))])
    assert decoded == frames
    assert i == len(highs)


# ------------------------------------------------------------------ 1-Wire

class OneWireDevice:
    def __init__(self, wait, pulse):
        self.wait, self.pulse = wait, pulse
        self.rise = None

    def tick(self, b):
        if self.rise is None and b.t >= 2 and not b.level(3, 2) and b.level(3, 1):
            self.rise = b.t - 1
        if self.rise is not None and self.pulse and \
                self.rise + self.wait <= b.t < self.rise + self.wait + self.pulse:
            return {3: 0}
        return {}


@pytest.mark.parametrize("wait,pulse,present", [
    (750, 3000, True), (3000, 12000, True), (1500, 6000, True), (0, 0, False),
    # sample point: the row reads the wire of cycle release + 3498
    (3498, 3000, True), (3499, 3000, False), (100, 3399, True), (100, 3398, False)])
def test_onewire_reset(wait, pulse, present):
    dev = OneWireDevice(wait, pulse)
    b = Bench(net_text("onewire_reset"), peers=[dev])
    b.until(lambda: b.marked("onewire.DONE"), 50000)
    b.clock(5)
    r = runs(b.wave(3))
    assert r[0] == (1, 0, 1) and r[1] == (0, 1, 24000)          # 480 us reset pulse
    assert dev.rise == 24001
    assert b.marked("onewire.PRESENT") == present
    assert b.marked("onewire.ABSENT") == (not present)
    assert b.fire_times("REC -> DONE") == [24001 + 3500 + 20500]
    assert b.faults == 0


# ------------------------------------------------------------------ two senders

def test_two_senders_priority():
    B = 16
    rng = random.Random(5)
    da = [rng.randrange(256) for _ in range(6)]
    db = [rng.randrange(256) for _ in range(6)]
    b = Bench(net_text("two_senders", B=B), peers=[Feeder(0, da, 8), Feeder(1, db, 8)])
    b.clock(10 * B * 13)
    frames = uart_decode(b.wave(8), B)
    assert [f[1] for f in frames] == da + db              # A wins every tie
    assert all(f[2] for f in frames)
    assert [f2[0] - f1[0] for f1, f2 in zip(frames, frames[1:])] == [10 * B] * 11
    assert b.faults == 0


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_two_senders_random(seed):
    B = 16
    rng = random.Random(seed)
    da = [rng.randrange(256) for _ in range(15)]
    db = [rng.randrange(256) for _ in range(15)]
    pa, pb = list(da), list(db)
    b = Bench(net_text("two_senders", B=B))
    for _ in range(10 * B * 45):
        if pa and b.tx_len(0) < 8 and rng.random() < 0.004:
            b.push(0, [pa.pop(0)])
        if pb and b.tx_len(1) < 8 and rng.random() < 0.004:
            b.push(1, [pb.pop(0)])
        b.clock()
    b.clock(10 * B * 32)
    frames = uart_decode(b.wave(8), B)
    sa = b.fire_times("A: IDLE BUS_FREE -> DATA")
    sb = b.fire_times("B: IDLE BUS_FREE -> DATA")
    assert len(frames) == len(sa) + len(sb) == 30
    who = {t + 1: "A" for t in sa} | {t + 1: "B" for t in sb}    # pin low one clock later
    assert [f[1] for f in frames if who[f[0]] == "A"] == da
    assert [f[1] for f in frames if who[f[0]] == "B"] == db
    assert all(f[2] for f in frames)
    assert all(f2[0] - f1[0] >= 10 * B for f1, f2 in zip(frames, frames[1:]))
    assert b.faults == 0


# ------------------------------------------------------------------ pncheck

# expected verdicts: deadlock and home-state are protocol choices, explained
# in nets/README.md; safety must PASS everywhere.
CHECKS = {
    "uart_tx": {"deadlock": "PASS", "home": "PASS"},
    "uart_rx": {"deadlock": "PASS", "home": "FAIL"},        # sticky FRAME_ERR
    "spi_ctrl": {"deadlock": "PASS", "home": "PASS"},
    "spi_dev": {"deadlock": "PASS", "home": "PASS"},
    "i2c_ctrl": {"deadlock": "PASS", "home": "FAIL"},       # ERR waits for the host
    "ws2812": {"deadlock": "PASS", "home": "PASS"},
    "onewire_reset": {"deadlock": "FAIL", "home": "FAIL"},  # single shot, ends in DONE
    "two_senders": {"deadlock": "PASS", "home": "PASS", "mutex": "PASS"},
}


@pytest.mark.parametrize("name", sorted(CHECKS))
def test_pncheck(name):
    rep = check_text(net_text(name), SPEC, name=name)
    assert rep.info["complete"]
    for prop in ("1-safety", "pin-driver exclusion", "counter-action exclusion", "channel-action exclusion"):
        assert rep.verdict(prop) == "PASS", rep.text()
    exp = CHECKS[name]
    assert rep.verdict("deadlock") == exp["deadlock"], rep.text()
    assert rep.verdict("home-state") == exp["home"], rep.text()
    if "mutex" in exp:
        assert rep.verdict("mutex") == "PASS", rep.text()


# ------------------------------------------------------------------ 4x2 fit

@pytest.mark.parametrize("name", sorted(set(CHECKS) - {"two_senders"}))
def test_fits_4x2(name):
    """Every single-protocol net fits the 4x2 (16 places, 16 rows, 2
    counters, 1 channel); two_senders needs 2 channels."""
    from petri import TT4X2
    asm.assemble(net_text(name), TT4X2)
