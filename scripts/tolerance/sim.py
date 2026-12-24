"""Tolerance benches: library nets against imperfect partners.

`Fast` is sw/petri/model.py's Model with one addition: while the inputs are
steady and no row is near firing it adds the waiting clocks to the ages in one
go. `check_fast` compares it with the plain model clock for clock.

Time is in clocks. Edges have real (fractional) times; the chip sees an edge at
the next whole clock. Disturbances are defined in evidence/tolerance/PREDICTIONS.md.
"""
import heapq
import math
import os
import random
import re
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "sw"))
from petri import Model, asm  # noqa: E402
from petri.config import FEAT_SAFE, regmap  # noqa: E402

CFG = FEAT_SAFE
RM = regmap(CFG)


# The net versions that were measured. modbus_rx, gpib_talker and spi_dev were
# changed afterwards; these edits undo the changes, so every number can be run again.
MEASURED = {"modbus_rx": {"GAP": "77*B/2"}, "demos/gpib_talker": {"S": 8}}
OUT = "WF    -> IDLE  when DCS_N high do DMISO release\n"
WR_OUT = "WR    -> IDLE  when DCS_N high do DMISO release\n"
THEN = {
    "demos/gpib_talker": [("when NDAC high after S-1 do DAV high", "when NDAC high do DAV high")],
    "spi_dev": [("WF    -> IDLE  when DCS_N high, n == 0 do push D0, DMISO release\n" + OUT, ""), (WR_OUT, WR_OUT + OUT)],
}


def net_text(path, **consts):
    with open(os.path.join(ROOT, "nets", path + ".pn")) as f:
        t = f.read()
    for now, then in THEN.get(path, []):
        assert t.count(now) == 1, now
        t = t.replace(now, then)
    for k, v in {**MEASURED.get(path, {}), **consts}.items():
        t, n = re.subn(rf"^const {k} = .*$", f"const {k} = {v}", t, flags=re.M)
        assert n == 1, k
    return t


class Fast(Model):
    """Model plus `advance`. Logs inputs, output changes and host writes."""

    def load(self, words, run=True):
        super().load(words, run)
        self.live = [i for i, r in enumerate(self.rows[:self.cfg.timed]) if r.IN]
        self.instant = [i for i, r in enumerate(self.rows) if r.IN and i >= self.cfg.timed]
        self.runs, self.outs, self.host = [], [(0, self.pin_out, self.pin_oe)], []
        self.rx = []                                        # bytes taken from channel 0
        return self

    def write(self, addr, value):
        self.host.append((self.t, addr, value))
        self.reg_write(addr, value)

    def advance(self, pins, n, stop=False):
        """n clocks with steady pins; with `stop`, end after an output change."""
        left = n
        while left:
            out, oe = self.pin_out, self.pin_oe
            r = self.step(pins)
            left -= 1
            if (r.pins_out, r.oe) != (out, oe):
                self.outs.append((self.t, r.pins_out, r.oe))   # first cycle it shows
                if stop:
                    break
            if left and not r.fired and self.s1 == self.s2 == self.s3 == pins and not self._pending:
                k = left
                if any(self._enabled(self.rows[i]) for i in self.instant):
                    continue
                en = [i for i in self.live if self._enabled(self.rows[i])]
                for i in en:
                    k = min(k, self.rows[i].delay - self.ages[i])
                if k > 0:
                    ages = [0] * self.cfg.timed
                    for i in en:
                        ages[i] = self.ages[i] + k
                    self.ages = ages
                    self.t += k
                    left -= k
        self.runs.append((pins, n - left))
        return n - left


class Bench:
    def __init__(self, path, idle_pins, **consts):
        self.a = asm.assemble_full(net_text(path, **consts), CFG)
        self.idle = idle_pins
        self.m = Fast(CFG)
        self.fresh()

    def fresh(self):
        self.m = Fast(CFG)
        self.m.load(self.a.words)
        self.m.advance(self.idle, 8)

    def place(self, name):
        return self.a.symbols["places"].index(name)

    def marked(self, name):
        return bool(self.m.marking >> self.place(name) & 1)

    def token_clr(self, name):
        p = self.place(name)
        self.m.write(RM["TOKEN_CLR"] + p // 16, 1 << p % 16)

    def level(self, pin, cycle):
        """Chip output `pin` in `cycle`; a released pin reads 1 (pull-up)."""
        for t, out, oe in reversed(self.m.outs):
            if t <= cycle:
                return out >> pin & 1 if pin >= 8 or oe >> pin & 1 else 1

    def play(self, pins):
        """Feed an array of input words, one per clock; returns RX bytes."""
        got = []
        cut = np.flatnonzero(np.diff(pins)) + 1
        edges = [0, *cut.tolist(), len(pins)]
        for a, b in zip(edges, edges[1:]):
            while a < b:
                a += self.m.advance(int(pins[a]), min(b - a, 2000))
                got += self.m.chans[0].rx
                self.m.rx += self.m.chans[0].rx
                self.m.chans[0].rx.clear()
        return got


# ------------------------------------------------------------- waveforms

class Noise:
    """One disturbance: kind in none, jitter, glitch, slow; size in clocks."""

    def __init__(self, kind, size, rng):
        self.kind, self.size, self.rng = kind, size, rng
        self.np = np.random.default_rng(rng.getrandbits(32))

    def move(self):
        return self.rng.choice((-1, 1)) * self.size if self.kind == "jitter" else 0


def render(edges, n, first, noise):
    """Levels per clock of one wire from real-time edges [(x, level), ...]."""
    v = np.full(n, first, np.int64)
    last = 0
    for x, lv in edges:
        x = max(x + noise.move(), last)
        last = x
        c = math.ceil(x)
        v[c:] = lv
        if noise.kind == "slow":
            e = min(math.ceil(x + noise.size), n)
            if e > c:
                v[c:e] = noise.np.integers(0, 2, e - c)
    return v


def glitch(wires, lo, hi, noise):
    """Invert one random wire for `size` clocks from a random clock in lo..hi."""
    if noise.kind == "glitch" and noise.size:
        w = noise.rng.choice(wires)
        a = noise.rng.randrange(lo, hi)
        w[a:a + noise.size] ^= 1


# ------------------------------------------------------------- open-loop nets

def uart_edges(x, data, T, stops):
    out, lv = [], 1
    for byte in data:
        for i, b in enumerate([0] + [byte >> i & 1 for i in range(8)] + [1]):
            if b != lv:
                out.append((x + i * T, b))
                lv = b
        x += (9 + stops) * T
    return out, x


class Uart:
    B = 434

    def __init__(self, size=8, gap=0):
        self.b, self.size, self.gap = Bench("uart_rx", 1 << 9), size, gap

    def message(self, noise, err=0.0):
        rng, T = noise.rng, self.B * (1 + err)
        data = [rng.randrange(256) for _ in range(self.size)]
        x, edges = 900 + rng.random(), []
        for d in data:
            e, x = uart_edges(x, [d], T, 1)
            edges += e
            x += self.gap * T * rng.uniform(1, 2)
        v = render(edges, int(x) + 6000, 1, noise)
        glitch([v], 900, int(x), noise)
        got = self.b.play(v << 9)
        return got == data and not self.b.marked("uart_rx.FRAME_ERR") and self.b.marked("uart_rx.IDLE")


class Modbus:
    B = 434

    def __init__(self, gap_chars=5.0, pause=0, quiet=None, **consts):
        self.b = Bench("modbus_rx", 1 << 9, **consts)
        self.gap_chars, self.pause, self.quiet = gap_chars, pause, quiet

    def message(self, noise, err=0.0):
        """Two frames of 1-4 bytes, then a long silence."""
        rng, T = noise.rng, self.B * (1 + err)
        frames = [[rng.randrange(256) for _ in range(rng.randint(2, 4))] for _ in range(2)]
        x, edges = 900 + rng.random(), []
        for k, f in enumerate(frames):
            for i, d in enumerate(f):
                e, x = uart_edges(x, [d], T, 2)
                edges += e
                if self.pause and i == 0:
                    x += self.pause
            if not k:
                x += self.quiet if self.quiet else self.gap_chars * 11 * T
        end = int(x)
        silence = 100000 if self.pause or self.quiet else 30000
        v = render(edges, end + silence, 1, noise)
        glitch([v], 900, end, noise)
        m, n0 = self.b.m, len(self.b.m.outs)
        got, frame_of = [], []
        cut = np.flatnonzero(np.diff(v)) + 1
        marks = lambda: len(m.outs) - n0                    # EOF is the only output
        for a, z in zip([0, *cut.tolist()], [*cut.tolist(), len(v)]):
            while a < z:
                a += m.advance(int(v[a]) << 9, min(z - a, 400))
                rx = m.chans[0].rx
                got += rx
                m.rx += rx
                frame_of += [marks()] * len(rx)
                rx.clear()
        out = [[g for g, k in zip(got, frame_of) if k == i] for i in range(marks())]
        return out == frames and len(got) == sum(map(len, frames)) \
            and not self.b.marked("modbus_rx.FRAME_ERR")


class Spi:
    """Mode 0 controller; samples MISO at the real time of its SCK rise."""
    SCK, MOSI, CS, MISO = 10, 11, 15, 2

    def __init__(self, half=8.0, late=0.0, echo=False):
        self.b, self.half, self.late, self.echo = Bench("spi_dev", 1 << 15), half, late, echo
        self.last = 0
        self.rx_only = 0        # messages whose received bytes were wrong

    def fresh(self):
        self.b.fresh()
        self.last = 0

    def message(self, noise, err=0.0):
        rng, h = noise.rng, self.half * (1 + err)
        data = [rng.randrange(256) for _ in range(rng.randint(1, 4))]
        reply = [] if self.echo else [rng.randrange(256) for _ in data]
        x = 300 + rng.random()
        cs, sck, mosi, rises = [(x, 0)], [], [], []
        lv = 0
        for i in range(8 * len(data)):
            bit = data[i // 8] >> (7 - i % 8) & 1
            if bit != lv:
                mosi.append((x + self.late, bit))
                lv = bit
            r = x + h + noise.move()
            rises.append(r)
            sck += [(r, 1), (x + 2 * h + noise.move(), 0)]
            x += 2 * h
        if lv:
            mosi.append((x + h, 0))
        cs.append((x + h, 1))
        n = int(x + h) + 40
        still = Noise("none", 0, rng) if noise.kind == "jitter" else noise
        w = [render(sck, n, 0, still), render(mosi, n, 0, noise), render(cs, n, 1, noise)]
        glitch(w, 300, int(x + h), noise)
        m = self.b.m
        t0 = m.t
        if not self.echo:
            m.chans[0].tx = list(reply)
        want = reply if not self.echo else [self.last] + data[:-1]
        got = self.b.play((w[0] << self.SCK) | (w[1] << self.MOSI) | (w[2] << self.CS))
        bits = [self.b.level(self.MISO, t0 + math.ceil(r)) for r in rises]
        miso = [sum(bits[8 * k + j] << (7 - j) for j in range(8)) for k in range(len(data))]
        self.last = data[-1]
        if not self.echo:
            del m.outs[:-1]
        self.rx_only += got != data
        return got == data and miso == want and self.b.marked("spi_dev.IDLE") and not m.chans[0].tx


class Referee:
    """A legal Fast-mode bus; every fourth transfer has a NACKed byte."""
    SCL, SDA, ALARM = 8, 9, 8

    def __init__(self, Q=32.5, late=0.0):
        self.b, self.Q, self.late, self.n = Bench("demos/i2c_referee", 3 << 8), Q, late, 0

    def message(self, noise, err=0.0):
        rng, Q = noise.rng, self.Q * (1 + err)
        self.n += 1
        nack = self.n % 4 == 0
        x = 300 + rng.random()
        scl, sda, lv = [], [], [1]

        def data(t, v):
            if v != lv[0]:
                sda.append((t, v))
                lv[0] = v

        segs = rng.randint(1, 2)
        for s in range(segs):
            rw = rng.randrange(2)
            body = [rng.randrange(8, 120) << 1 | rw] + [rng.randrange(256) for _ in range(rng.randint(1, 3))]
            if s:                                       # repeated START: x is an SCL fall
                data(x + Q + self.late, 1)
                scl.append((x + 2 * Q, 1))
                x += 4 * Q
            data(x, 0)
            scl.append((x + 2 * Q, 0))
            x += 2 * Q
            bad = rng.randrange(1 if rw else len(body)) if nack and s == segs - 1 else None
            for i, byte in enumerate(body):
                ack = int(bool(rw) and i == len(body) - 1 or i == bad)
                for v in [byte >> (7 - k) & 1 for k in range(8)] + [ack]:
                    data(x + Q + self.late, v)
                    scl += [(x + 2 * Q, 1), (x + 4 * Q, 0)]
                    x += 4 * Q
                if i == bad:
                    break
        data(x + Q + self.late, 0)
        scl.append((x + 2 * Q, 1))
        data(x + 4 * Q, 1)
        n = int(x + 6 * Q) + 340
        w = [render(scl, n, 1, noise), render(sda, n, 1, noise)]
        glitch(w, 300, int(x + 4 * Q), noise)
        self.b.play(w[0] << self.SCL | w[1] << self.SDA)
        alarm = self.b.level(self.ALARM, self.b.m.t)
        ok = alarm == int(nack) and self.b.marked("ref.IDLE")
        if alarm:
            self.b.token_clr("ref.ERR")
        self.b.m.advance(3 << 8, 300)
        return ok


# ------------------------------------------------------------- closed-loop nets

class World:
    """Event loop: partners react to the chip's pins, the chip to the partners'.
    Partners see the true wires. The chip's inputs pass through `noise` and,
    per pin, a lag in clocks."""

    def __init__(self, bench, pins, noise, lag=None):
        self.b, self.m, self.pins, self.noise = bench, bench.m, pins, noise
        self.true = {p: 1 for p in pins}
        self.seen = dict(self.true)
        self.flip = {p: 0 for p in pins}
        self.gen = {p: 0 for p in pins}
        self.lag = lag or {}
        self.heap, self.k = [], 0
        self.out_hook = None

    def at(self, cycle, fn):
        self.k += 1
        heapq.heappush(self.heap, (max(cycle, self.m.t), self.k, fn))

    def wire(self, pin, lv):
        """The true level of an input wire is `lv` from this cycle on."""
        if self.true[pin] == lv:
            return
        self.true[pin] = lv
        t = self.m.t + self.lag.get(pin, 0)
        self.gen[pin] += 1
        g = self.gen[pin]

        def put(v, last):
            def f():
                if last or self.gen[pin] == g:
                    self.seen[pin] = v
            return f
        if self.noise.kind == "slow":
            for i in range(self.noise.size):
                self.at(t + i, put(self.noise.rng.randrange(2), False))
            self.at(t + self.noise.size, put(lv, False))
        else:
            self.at(t, put(lv, True))

    def glitch_at(self, a):
        p = self.noise.rng.choice(self.pins)

        def f():
            self.flip[p] ^= 1
        self.at(a, f)
        self.at(a + self.noise.size, f)

    def run(self, done, limit):
        m, end = self.m, self.m.t + limit
        while not done():
            if m.t >= end:
                return False
            while self.heap and self.heap[0][0] <= m.t:
                heapq.heappop(self.heap)[2]()
            n = min(end, self.heap[0][0] if self.heap else end) - m.t
            if n <= 0:
                continue
            word = 0
            for p in self.pins:
                word |= (self.seen[p] ^ self.flip[p]) << p
            was = (m.pin_out, m.pin_oe)
            m.advance(word, n, stop=True)
            if (m.pin_out, m.pin_oe) != was:
                self.out_hook()
        return True


class I2c:
    """i2c_ctrl / i2c_timeout against a target that may stretch, answer late
    or not acknowledge. ack: clocks from the first low SCL cycle to SDA low.
    hold: clocks SCL stays low after its fall (0: no stretch) on random bits.
    ack_after: ACK this many clocks after the target's own SCL release.
    past: SCL held this many clocks after the controller let go."""
    SCL, SDA = 0, 1

    def __init__(self, net="i2c_ctrl", chan=0, ack=20, hold=600, p=0.3, ack_after=None, past=None, **consts):
        self.b = Bench(net, 3, **consts)
        self.net, self.chan, self.ack, self.hold = net, chan, ack, hold
        self.p, self.ack_after, self.past = p, ack_after, past
        self.times = {}

    def note(self, k, v):
        self.times[k] = min(v, self.times.get(k, v))

    def message(self, noise, err=0.0):
        rng, m = noise.rng, self.b.m
        addr = rng.randrange(8, 120)
        msg = [addr << 1] + [rng.randrange(256) for _ in range(rng.randint(1, 3))]
        nack = rng.randrange(len(msg)) if rng.random() < 0.25 else None
        want = msg if nack is None else msg[:nack + 1]
        w = World(self.b, [self.SCL, self.SDA], noise)
        pull = {self.SCL: 1, self.SDA: 1}                   # the target's side
        st = dict(got=None, bits=0, byte=0, phase="data", stop=False, i=0,
                  fall=None, rise=None, release=None)
        times = {}

        def chip(p):
            return 1 if not m.pin_oe >> p & 1 else m.pin_out >> p & 1

        def note(k, v):
            times[k] = min(v, times.get(k, v))

        def pull_at(t, pin, v):
            def f():
                pull[pin] = v
                update(True)
            w.at(t, f)

        def update(own=False):
            t = m.t
            if self.past is not None and chip(self.SCL) and st["release"] is None and not w.true[self.SCL]:
                st["release"] = t                           # the controller let go now
                if st.get("hold_now"):
                    pull_at(t + self.past, self.SCL, 1)
            scl, sda = chip(self.SCL) & pull[self.SCL], chip(self.SDA) & pull[self.SDA]
            oscl, osda = w.true[self.SCL], w.true[self.SDA]
            w.wire(self.SCL, scl)
            w.wire(self.SDA, sda)
            if oscl and scl and osda != sda and not own:
                if not sda:
                    st.update(got=[], bits=0, byte=0, phase="data", start=t)
                else:
                    st["stop"] = True
                    for d in (260, 300, 600, 1200, 2400):       # look again whether the net is idle
                        w.at(t + d, lambda: None)
                    note("tSU;STO", t - st["rise"])
            elif not oscl and scl:
                note("tLOW", t - st["fall"])
                st["rise"] = t
                if st["phase"] == "data" and st["got"] is not None:
                    st["byte"] = st["byte"] << 1 | sda
                    st["bits"] += 1
            elif oscl and not scl:
                note("tHIGH" if st["rise"] else "tHD;STA", t - (st["rise"] or st["start"]))
                st["fall"] = t
                st["release"] = None
                k = 0
                if self.past is not None:
                    st["hold_now"] = rng.random() < self.p
                    if st["hold_now"]:
                        pull[self.SCL] = 0
                elif self.hold and rng.random() < self.p:
                    k = self.hold if rng.random() < .5 else rng.randint(1, self.hold)
                if st["phase"] == "ack":
                    pull_at(t + 1, self.SDA, 1)
                    st.update(phase="data", bits=0, byte=0)
                elif st["bits"] == 8:
                    st["got"].append(st["byte"])
                    st["phase"] = "ack"
                    if st["i"] != nack:
                        if self.ack_after is not None:
                            k = 600
                            pull_at(t + k + self.ack_after, self.SDA, 0)
                        else:
                            d = self.ack if rng.random() < .5 else rng.randint(1, self.ack)
                            if k and self.ack < 250:
                                d = min(d, k)
                            pull_at(t + d, self.SDA, 0)
                    st["i"] += 1
                if k:
                    pull_at(t + 1, self.SCL, 0)
                    pull_at(t + max(k, 2), self.SCL, 1)
        w.out_hook = update
        t0 = m.t
        for i, v in enumerate(msg):
            w.at(t0 + 240 * i, lambda v=v: m.write(RM["CHAN"] + 2 * self.chan + 1, v))
        if noise.kind == "glitch" and noise.size:
            w.glitch_at(t0 + rng.randrange(1, 9 * 502 * len(want) + 1200))
        slack = 9 * 4 * len(msg) * max(self.hold, self.past or 0, 600) + 100000
        N = self.net + "."
        w.run(lambda: st["stop"] and (self.b.marked(N + "IDLE")), slack)
        w.run(lambda: False, 600 + (noise.size if noise.kind == "slow" else 0))
        for k, v in times.items():
            self.note(k, v)
        ok = st["stop"] and st["got"] == want and self.b.marked(N + "IDLE") \
            and self.b.marked(N + "ERR") == (nack is not None) and not m.chans[self.chan].tx
        if self.net == "i2c_timeout":
            ok = ok and not self.b.marked(N + "TOUT")
        if self.b.marked(N + "ERR"):
            self.b.token_clr(N + "ERR")
            m.advance(3, 260)
        return ok


class Gpib:
    """gpib_talker with three listeners (the ones in sw/tests/test_demos_gpib.py,
    event driven). speeds: clocks per step of each listener."""
    DAV, NRFD, NDAC = 8, 9, 10
    MIXED = ((0, 2), (3, 25), (40, 160))
    QUICK = ((0, 2),) * 3

    def __init__(self, speeds=MIXED, lag=None, paced=False, **consts):
        self.paced = paced      # two bytes every 1400 clocks, as a host on SPI could
        self.b, self.speeds, self.lag = Bench("demos/gpib_talker", 3 << 9, **consts), speeds, lag
        self.t1 = None

    def message(self, noise, err=0.0):
        """40 bytes with the FIFO kept full."""
        rng = noise.rng
        self.b.fresh()
        m = self.b.m
        data = [rng.randrange(256) for _ in range(40)]
        w = World(self.b, [self.NRFD, self.NDAC], noise, self.lag)
        got = [[], [], []]
        line = {self.NRFD: [0, 0, 0], self.NDAC: [0, 0, 0]}
        wait = {}
        todo = list(data)
        dio = [m.t, None]

        def dav():
            return m.pin_out >> self.DAV & 1

        def drive(pin, i, v):
            line[pin][i] = v
            w.wire(pin, min(line[pin]))

        def listener(i):
            lo, hi = self.speeds[i]
            while True:
                yield rng.randint(lo, hi) + 1
                drive(self.NRFD, i, 1)
                yield "dav0"
                yield rng.randint(lo, hi) + 1
                drive(self.NRFD, i, 0)
                yield rng.randint(lo, hi) + 1
                got[i].append((m.pin_out | ~m.pin_oe) & 0xFF)
                drive(self.NDAC, i, 1)
                yield "dav1"
                yield rng.randint(lo, hi) + 1
                drive(self.NDAC, i, 0)

        def go(i, p):
            x = next(p)
            if isinstance(x, int):
                w.at(m.t + x, lambda: go(i, p))
            elif dav() == int(x[-1]):
                w.at(m.t + 1, lambda: go(i, p))
            else:
                wait[i] = (int(x[-1]), p)

        def out():
            v = m.pin_oe & 0xFF
            if v != dio[1]:
                dio[:] = [m.t, v]
            elif not dav():
                self.t1 = min(self.t1 or 10**9, m.t - dio[0])
            for i, (lv, p) in list(wait.items()):
                if dav() == lv:
                    del wait[i]
                    w.at(m.t + 1, lambda i=i, p=p: go(i, p))

        def feed():
            if self.paced:
                return
            while todo and len(m.chans[0].tx) < 4:
                m.chans[0].tx.append(todo.pop(0))
        w.out_hook = lambda: (out(), feed())
        for i in range(3):
            w.at(m.t, lambda p=listener(i), i=i: go(i, p))
        w.at(m.t, lambda: w.wire(self.NRFD, 0))
        w.at(m.t, lambda: w.wire(self.NDAC, 0))
        w.at(m.t + 5, feed)
        if self.paced:
            for k, v in enumerate(data):
                w.at(m.t + 300 + 1400 * (k // 2) + 240 * (k % 2), lambda v=v: m.write(RM["CHAN"] + 1, v))
        lag = max((self.lag or {0: 0}).values())
        per = 60 + 4 * sum(hi for _, hi in self.speeds) + 4 * lag + (8 * noise.size if noise.kind == "slow" else 0)
        if noise.kind == "glitch" and noise.size:
            w.glitch_at(m.t + rng.randrange(200, 12000 if self.speeds is self.MIXED else 1200))
        w.run(lambda: all(len(g) >= 40 for g in got) and dav(), 60 * per + 40000 * self.paced)
        w.run(lambda: False, 200)
        return all(g == data for g in got)


# ------------------------------------------------------------- self-check

def check_fast(seed=1):
    """Every open- and closed-loop bench's inputs again on the plain Model."""
    total = 0
    for net, kind, size in ((Uart(2), "glitch", 90), (Modbus(), "jitter", 100), (Spi(), "slow", 2),
                            (Referee(), "slow", 3), (I2c(), "glitch", 260),
                            (I2c("i2c_timeout", 1), "slow", 20)):
        noise = Noise(kind, size, random.Random(seed))
        if isinstance(net, Spi):
            net.echo = True
        for _ in range(4):
            net.message(noise)
        a = net.b.m
        b = Model(CFG)
        b.load(net.b.a.words)
        host = {}
        for t, addr, v in a.host:
            host.setdefault(t, []).append((addr, v))
        outs = [(0, b.pin_out, b.pin_oe)]
        for pins, n in a.runs:
            for _ in range(n):
                for h in host.get(b.t, ()):
                    b.reg_write(*h)
                r = b.step(pins)
                if (r.pins_out, r.oe) != outs[-1][1:]:
                    outs.append((b.t, r.pins_out, r.oe))
        assert (a.t, a.marking, a.ages, a.counters, a.fired_sticky, a.pin_out, a.pin_oe) == \
            (b.t, b.marking, b.ages, b.counters, b.fired_sticky, b.pin_out, b.pin_oe), type(net)
        assert [c.sr for c in a.chans] == [c.sr for c in b.chans]
        assert outs[-len(a.outs):] == a.outs or isinstance(net, Spi) and outs[-1] == a.outs[-1]
        total += b.t
    return total


if __name__ == "__main__":
    print("clocks identical on Fast and Model:", check_fast())
    for name, net in (("uart", Uart()), ("modbus", Modbus()), ("spi", Spi()), ("spi echo", Spi(echo=True)),
                      ("referee", Referee()), ("i2c", I2c()), ("i2c_timeout", I2c("i2c_timeout", 1)),
                      ("gpib", Gpib()), ("gpib quick", Gpib(Gpib.QUICK))):
        noise = Noise("none", 0, random.Random(2))
        bad = 0
        for _ in range(30):
            bad += not net.message(noise)
        print(f"{name}: {bad} errors in 30 clean messages", getattr(net, "times", ""), getattr(net, "t1", ""))
