"""Host, nets and checks for the throughput measurements (see sweep.py).

Everything the host does is an SPI frame on the chip's pins. The library host is
host/petrichip.py itself.
"""
import ctypes as ct
import os
import random
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BUILD = os.path.join(ROOT, "build", "throughput")
LIB = os.path.join(BUILD, "libsim.dylib" if sys.platform == "darwin" else "libsim.so")
sys.path[:0] = [os.path.join(ROOT, "host"), os.path.join(ROOT, "sw")]
from petri import PRESETS, asm  # noqa: E402

CFG = PRESETS["feat-safe"]
UTX, URX, SPID, SPIC, I2C, WS, GPIB = (1 << i for i in range(7))
STALL = 500000                              # give up after this many half periods: 40 ms at 6.25 MHz
FAST, SLOW = 4, 100                         # half period of SCK in clocks: 6.25 MHz, 250 kHz


def build():
    os.makedirs(BUILD, exist_ok=True)
    src = [os.path.join(ROOT, *p) for p in (("src", "tt_um_petrichip.v"), ("src", "petrichip_core.v"),
                                            ("scripts", "throughput", "sim.cpp"))]
    if os.path.exists(LIB) and os.path.getmtime(LIB) > max(map(os.path.getmtime, src)):
        return
    subprocess.run(["nice", "-n", "10", "verilator", "--cc", "--build", "-j", "1", "-O3", "-Wno-fatal", "-Wno-lint",
                    "--top-module", "tt_um_petrichip", "-CFLAGS", "-O3 -mcpu=native -fPIC -std=c++17", "-MAKEFLAGS", "OPT_FAST=-O3 OPT_SLOW=-O1",
                    "--x-assign", "fast", "--x-initial", "fast", "--no-timing", "--lib-create", "ptsim",
                    "--Mdir", BUILD, *src], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    made = [os.path.join(BUILD, n) for n in ("libptsim.dylib", "libptsim.so") if os.path.exists(os.path.join(BUILD, n))]
    os.replace(made[0], LIB)


build()
import petrichip  # noqa: E402

L = ct.CDLL(LIB)
L.sim_new.restype = ct.c_void_p
for name, res, args in (
        ("free", None, ""), ("reset", None, ""), ("run", None, "l"), ("time", ct.c_long, ""), ("half", None, "i"),
        ("begin", None, ""), ("byte", ct.c_int, "i"), ("end", None, ""), ("transfer", None, "sis"),
        ("peers", None, "i"), ("uart_dec", None, "i"), ("uart_send", None, "silllll"), ("spi_dev", None, "si"),
        ("spi_ctl", None, "sild"), ("ws", None, "iiii"), ("count", ct.c_int, "i"), ("log", None, "ipp"),
        ("stat", ct.c_long, "ii")):
    f = getattr(L, "sim_" + name)
    f.restype = res
    f.argtypes = [ct.c_void_p] + [{"l": ct.c_long, "i": ct.c_int, "s": ct.c_char_p, "d": ct.c_double,
                                   "p": ct.c_void_p}[c] for c in args]


class Rig:
    """The chip and a transport for petrichip.Chip. `slip`: before one frame in 16
    the host waits 0 to 15 clocks (times h/4), so that a lucky lock-step cannot
    pass. `pause`: (length, spacing) stops the host now and then."""

    def __init__(self, h=FAST, seed=0, pause=None):
        self.s, self.h, self.rng, self.pause, self.pauses = L.sim_new(), h, random.Random(seed), None, 0
        self.want_pause, self.next_pause, self.frames, self.slip = pause, 0, 0, False
        self.cs_once, self.i2c_bytes = True, 0
        L.sim_half(self.s, h)

    def close(self):
        L.sim_free(self.s)

    @property
    def t(self):
        return L.sim_time(self.s)

    def run(self, n):
        L.sim_run(self.s, max(0, int(n)))

    def until(self, t):
        self.run(t - self.t)

    def before(self):
        self.frames += 1
        if self.slip and self.broken():
            raise Fail(self.broken())
        if self.slip and self.rng.random() < 1 / 16:
            self.run(self.rng.randrange(16) * self.h // 4)
        if self.pause and self.t >= self.next_pause:
            self.run(self.pause[0])
            self.pauses += 1
            self.next_pause = self.t + self.pause[1] + self.rng.randrange(self.pause[1])

    def broken(self):
        """What has already gone wrong on the wire, so that a bad run stops early."""
        if self.cs_once and self.stat(2, 2) > 1:
            return "chip select rose inside the transfer"
        if self.stat(4, 4) and L.sim_count(self.s, 4) < self.i2c_bytes:
            return "I2C stop inside the transfer"
        if self.stat(0, 0) or self.stat(5, 0):
            return "gap on the wire"

    def live(self):
        """The transfer begins: slips and pauses from here on."""
        self.slip, self.pause = True, self.want_pause
        if self.pause:
            self.next_pause = self.t + 2 * self.pause[1]

    # the transport of petrichip.Chip
    def transfer(self, tx):
        self.before()
        rx = ct.create_string_buffer(len(tx))
        L.sim_transfer(self.s, bytes(tx), len(tx), rx)
        return rx.raw

    def reset(self):
        L.sim_reset(self.s)

    def ticks_ms(self):
        return self.t // 50000

    # word by word, for frames whose length depends on what came back
    def begin(self, cmd):
        self.before()
        L.sim_begin(self.s)
        L.sim_byte(self.s, cmd)

    def word(self, v=0):
        return L.sim_byte(self.s, v >> 8) << 8 | L.sim_byte(self.s, v & 0xFF)

    def end(self):
        L.sim_end(self.s)

    def stat(self, peer, what):
        return L.sim_stat(self.s, peer, what)

    def log(self, peer):
        n = L.sim_count(self.s, peer)
        b, at = ct.create_string_buffer(n + 1), (ct.c_long * (n + 1))()
        L.sim_log(self.s, peer, b, at)
        return b.raw[:n], list(at)[:n]


def frame(n, h=FAST):
    return h * (19 + 32 * n)


def net_text(name, **const):
    path = os.path.join(ROOT, "nets", name + ".pn")
    if not os.path.exists(path):
        path = os.path.join(ROOT, "nets", "demos", name + ".pn")
    text = open(path).read()
    for k, v in const.items():
        text, n = re.subn(rf"(?m)^const {k} = [^#\n]*", f"const {k} = {v} ", text)
        assert n == 1, (name, k)
    return text


class Fail(Exception):
    pass


def same(what, got, want):
    if got != want:
        i = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        raise Fail(f"{what}: {len(got)} of {len(want)} bytes, first difference at byte {i}")


def rate(at):
    """Bytes a second between the first and the last byte."""
    return (len(at) - 1) / (at[-1] - at[0]) * 50e6 if len(at) > 1 else 0.0


# ---------------------------------------------------------------- the nets
class Net:
    """One library net: its constants at a given rate, its peer and its checks.
    v is the constant that sets the rate. P(v) is clocks per byte on the wire."""
    tx = rx = None              # channel numbers the host uses
    err = None                  # sticky error place
    drops = False               # replies are thrown away, so the overrun flag is expected
    lead = 0                    # clocks from RUN to the first load, less one byte time per byte

    def __init__(self, v):
        self.v = v
        self.a = asm.assemble_full(net_text(self.name, **self.const()), CFG)

    def const(self):
        return {}

    def setup(self, rig, data, back):
        """Peers ready. data: host to wire. back: wire to host."""

    def go(self, rig, at):
        """A net whose peer sets the pace starts it here."""

    def check(self, rig, data, back):
        """Raise Fail, or return the byte rate on the wire."""


class UartTx(Net):
    name, tx, unit = "uart_tx", 0, "Mbaud"
    const = lambda self: {"B": self.v}
    P = lambda self: 10 * self.v
    wire = lambda self: 50 / self.v

    def setup(self, rig, data, back):
        L.sim_peers(rig.s, UTX)
        L.sim_uart_dec(rig.s, self.v)

    def check(self, rig, data, back):
        b, at = rig.log(0)
        same("UART out", b, data)
        if rig.stat(0, 1):
            raise Fail("bad start or stop bit")
        if rig.stat(0, 0):
            raise Fail(f"{rig.stat(0, 0)} gaps on the wire")
        return rate(at)


class UartRx(Net):
    name, rx, err, unit = "uart_rx", 0, "FRAME_ERR", "Mbaud"
    const = lambda self: {"B": self.v}
    P = lambda self: 10 * self.v
    wire = lambda self: 50 / self.v
    frame = silence = 0

    def setup(self, rig, data, back):
        L.sim_peers(rig.s, URX)
        self.back = back

    def go(self, rig, at):
        self.at = at
        L.sim_uart_send(rig.s, self.back, len(self.back), at, self.P(), self.v, self.frame, self.silence)

    def check(self, rig, data, back):
        return 50e6 / self.P()


class ModbusRx(UartRx):
    name = "modbus_rx"                          # 8N2, frames of 250 bytes, silence 3.5 characters or 1750 us
    P = lambda self: 11 * self.v
    frame = 250
    silence = property(lambda self: max(77 * self.v // 2, 87500))

    def const(self):                            # GAP as the net's comment asks
        return {"B": self.v, "GAP": 62500 if self.v < 2604 else 55 * self.v // 2}

    def check(self, rig, data, back):
        want = -(-len(back) // self.frame)
        rig.run(self.silence)
        if rig.stat(1, 5) != want:
            raise Fail(f"{rig.stat(1, 5)} frame ends, not {want}")
        return 50e6 / self.P()


class SpiCtrl(Net):
    name, tx, rx, unit = "spi_ctrl", 0, 0, "MHz"
    const = lambda self: {"H": self.v}
    P = lambda self: 16 * self.v + 2
    wire = lambda self: 25 / self.v

    def setup(self, rig, data, back):
        L.sim_peers(rig.s, SPID)
        L.sim_spi_dev(rig.s, back, len(back))

    def check(self, rig, data, back):
        b, at = rig.log(2)
        same("MOSI", b, data)
        if rig.stat(2, 2) != 1:
            raise Fail(f"chip select fell {rig.stat(2, 2)} times")
        return rate(at)


class SpiCtrlSend(SpiCtrl):
    rx, drops = None, True


class SpiCtrlLoose(SpiCtrl):
    """Chip select may rise between bytes: only the bytes count (raw link)."""
    def check(self, rig, data, back):
        b, at = rig.log(2)
        same("MOSI", b, data)
        return rate(at)


class SpiDev(Net):
    name, tx, rx, unit = "spi_dev", 0, 0, "MHz"   # v = clocks per byte
    P = lambda self: self.v
    wire = lambda self: 400 / self.v

    def setup(self, rig, data, back):
        L.sim_peers(rig.s, SPIC)
        self.back = back

    def go(self, rig, at):
        L.sim_spi_ctl(rig.s, self.back, len(self.back), at, self.v)

    def check(self, rig, data, back):
        b, at = rig.log(3)
        if self.tx is not None:
            same("MISO", b, data)
        return rate(at)


class SpiDevReceive(SpiDev):
    tx = None                                   # the host queues no replies


class I2cCtrl(Net):
    name, tx, err, unit = "i2c_ctrl", 0, "ERR", "MHz"
    const = lambda self: {"Q": self.v}
    P = lambda self: 36 * self.v + 19
    lead = property(lambda self: 2 * self.v)
    wire = lambda self: 50 / (4 * self.v + 2)

    def setup(self, rig, data, back):
        L.sim_peers(rig.s, I2C)

    def check(self, rig, data, back):
        b, at = rig.log(4)
        same("I2C", b, data)
        if (rig.stat(4, 3), rig.stat(4, 4)) != (1, 1):
            raise Fail(f"{rig.stat(4, 3)} starts and {rig.stat(4, 4)} stops, not one of each")
        return rate(at)


class Ws2812(Net):
    name, tx, unit = "ws2812", 0, "MHz"         # v = clocks per bit, 63 = 794 kHz
    P = lambda self: 8 * self.v + 1
    wire = lambda self: 50 / self.v

    def times(self):
        h0, h1 = round(self.v * 20 / 63), round(self.v * 40 / 63)
        return h0, self.v - h0, h1, self.v - h1

    def const(self):
        return dict(zip(("HIGH0", "LOW0", "HIGH1", "LOW1"), self.times()))

    def setup(self, rig, data, back):
        L.sim_peers(rig.s, WS)
        L.sim_ws(rig.s, *self.times())

    def check(self, rig, data, back):
        b, at = rig.log(5)
        same("LED data", b, data)
        if rig.stat(5, 1):
            raise Fail(f"{rig.stat(5, 1)} wrong pulse lengths")
        if rig.stat(5, 0):
            raise Fail(f"{rig.stat(5, 0)} gaps on the wire")
        return rate(at)


class Gpib(Net):
    name, tx, unit = "gpib_talker", 0, "MB/s"
    const = lambda self: {"S": self.v}
    P = lambda self: 2 * self.v + 11        # measured between bytes already queued
    wire = lambda self: 50 / self.P()

    def setup(self, rig, data, back):
        L.sim_peers(rig.s, GPIB)

    def check(self, rig, data, back):
        b, at = rig.log(6)
        same("GPIB", b, data)
        return rate(at)


# ---------------------------------------------------------------- the hosts
STATUS, CTRL, CHAN = petrichip.STATUS, petrichip.CTRL, petrichip.CHAN
TXE, TXF, RXE, RXF, OVR = (petrichip.TX_EMPTY, petrichip.TX_FULL, petrichip.RX_EMPTY, petrichip.RX_FULL,
                           petrichip.OVERRUN)


def library(chip, rig, net, data, n):
    """host/petrichip.py's own calls."""
    ms = STALL * rig.h // 50000                 # shorter than its default of a second, to fail sooner
    if net.tx is None:
        return chip.read(net.rx, n, ms)
    if net.rx is None:
        return chip.write(net.tx, data, ms)
    return chip.exchange(net.tx, data, net.rx, ms)


def joined(chip, rig, net, data, n):
    """One frame reads D_CFG and goes on into D_FIFO for as many bytes as the
    flags promise (4 if full, else 1). The same flags say how many to write."""
    tx, rx = net.tx, net.rx
    k, got, sent, last = rx if rx is not None else tx, [], 0, rig.t
    data = data or b""
    while len(got) < (n if rx is not None else 0) or sent < len(data):
        rig.begin(0x80 | CHAN + 2 * k)
        v, moved = rig.word(), 0
        if rx is not None:
            if v & OVR:
                rig.end()
                raise Fail(f"overrun after {len(got)} bytes")
            moved = min(n - len(got), 4 if v & RXF else 0 if v & RXE else 1)
            got += [rig.word() & 0xFF for _ in range(moved)]
        rig.end()
        if sent < len(data):
            room = 4 if v & TXE else 0 if v & TXF else 1
            if rx is not None:
                room = min(room, 4 - (sent - len(got)))
            part = data[sent:sent + room]
            if part:
                chip.write_reg(CHAN + 2 * tx + 1, *part)
            sent += len(part)
            moved += len(part)
        if moved:
            last = rig.t
        elif rig.t - last > STALL * rig.h:
            raise Fail("nothing moved any more")
    return bytes(got)


# When word w of a frame begun at clock s acts, in half periods and clocks
lands = lambda s, w, h: s + h * (48 + 32 * w) + 2      # a write reaches the FIFO, or a read pops it
latched = lambda s, w, h: s + h * (16 + 32 * w) + 3    # a read takes its value


def plan(net, N, h):
    """Best timing of the bursts: (margin, write offset, read offset, c), in
    clocks after RUN. Byte i leaves the TX FIFO at d + iP and reaches the RX
    FIFO at d + (i + 1)P. Write burst j carries bytes 4 + jN .., read burst j
    bytes c + jN ... The margin is the smallest distance from a late byte or a
    full FIFO."""
    P, D = net.P(), 4
    span, f, ends = N * P, frame(N, h), (0, N - 1)
    step = max(4, span // 400)
    W = {s: min(min(net.lead + (w + 4) * P - lands(s, w, h), lands(s, w, h) - (net.lead + (w + 4 - D) * P))
                for w in ends) for s in range(0, 2 * span, step)}
    good = {s: m for s, m in W.items() if m > 0}
    if f > span or net.rx is not None and 2 * f > span:
        return None
    if net.rx is None:
        return max(((m, s, None, 0) for s, m in good.items()), default=None)
    R = {s: min(min(latched(s, w, h) - (net.lead + (w + 1) * P), net.lead + (w + 1 + D) * P - lands(s, w, h))
                for w in ends) for s in range(0, 3 * span, step)}
    best = None
    for a, m in good.items():
        for b, q in R.items():
            if q <= 0 or best and min(m, q) <= best[0]:
                continue
            for c in range(N):
                gap = (b + c * P - a) % span
                if f <= gap <= span - f:
                    best = (min(m, q), a, b + c * P, c)
                    break
    return best


def timed(N):
    """No polling: bursts of N bytes on a timer, 4 bytes already queued before
    RUN. Needs the byte period, so only for nets that set it themselves."""
    def host(chip, rig, net, data, n):
        rig.slip = False
        _, a, b, c = plan(net, N, rig.h)
        span, t0 = N * net.P(), rig.t - 3 * rig.h + 1           # RUN landed as the frame ended
        ev = [(a + j * span, "w", data[4 + j * N: 4 + (j + 1) * N]) for j in range(-(-(n - 4) // N))]
        if b is not None:
            for j in range(-1, -(-(n - c) // N)):               # the first burst may be a short one
                lo, hi = max(0, c + j * N), min(n, c + (j + 1) * N)
                if hi > lo:
                    ev.append((b + j * span + 32 * rig.h * (lo - c - j * N), "r", hi - lo))
        got = []
        for at, what, x in sorted(ev, key=lambda e: e[0]):
            if rig.t > t0 + at:
                raise Fail("the link is too slow for this schedule")
            rig.until(t0 + at)
            if what == "w":
                chip.write_reg(CHAN + 2 * net.tx + 1, *x)
            else:
                got += [w & 0xFF for w in chip.read_reg(CHAN + 2 * net.rx + 1, x)]
        return bytes(got)
    host.__name__, host.preload = f"timed, bursts of {N}", 4
    return host


def one_run(net, host, n=2000, h=FAST, seed=0, pause=None, keep=False, wait=None):
    """Load, move n bytes, check everything. Returns a dict."""
    rng = random.Random(f"{net.name} {seed}")
    data = rng.randbytes(n) if net.tx is not None else None
    back = rng.randbytes(n) if net.rx is not None else rng.randbytes(1)
    rig = Rig(h, seed, pause)
    r = dict(ok=False, why="", rate=0.0, clocks=0, overrun=0, pauses=0)
    try:
        chip = petrichip.Chip(rig)
        chip.load(list(net.a.words))
        net.setup(rig, data, back)
        rig.cs_once, rig.i2c_bytes = not isinstance(net, SpiCtrlLoose), n
        if getattr(host, "preload", 0):
            chip.write(net.tx, data[:4])
        chip.start()
        rig.live()
        t0 = rig.t
        if hasattr(net, "back"):
            lead = 8 * frame(4, h)
            net.go(rig, rig.t + lead + int(rng.random() * net.P()))
        try:
            got = host(chip, rig, net, data, n)
        except petrichip.PetriError as e:
            raise Fail(str(e).split(":")[0].split(". ")[0])
        finally:
            r["pauses"], rig.pause = rig.pauses, None
        if net.rx is not None:
            same("host received", got, back)
        rig.run((wait or 6) * net.P() + 200 * (net.name == "i2c_ctrl"))
        r["rate"] = net.check(rig, data, back)
        r["clocks"] = rig.t - t0
        faults = chip.faults()
        r["overrun"] = int(any("lost a byte" in f for f in faults))
        if faults and not net.drops:
            raise Fail(faults[0])
        names = [p or "" for p in net.a.symbols["places"]]
        if net.err and any(names[p].endswith("." + net.err) for p in chip.tokens()):
            raise Fail(net.err)
        r["ok"] = True
    except Fail as e:
        r["why"] = str(e)
    finally:
        rig.close()
    return r


# ---------------------------------------------------------------- four.pn
class Four:
    """UART out (0), UART in (1), SPI (2) and I2C (3) at once. n bytes on every
    stream; with spi=None the SPI stream runs for as long as the others do."""
    def __init__(self, B, H, Q, loose=False):
        self.B, self.H, self.Q, self.loose = B, H, Q, loose
        self.a = asm.assemble_full(net_text("four", B=B, H=H, Q=Q), CFG)
        self.P = dict(uart=10 * B, spi=16 * H + 2, i2c=36 * Q + 19)


def status_host(chip, rig, net, out, n_rx, endless):
    """Sharing the link: read STATUS once, then move one byte for every channel
    whose flag allows it, receivers first, then poll again. SPI never has more
    than 4 bytes under way, so its replies always fit."""
    sent, got, order = {0: 4, 2: 4, 3: 4}, {1: [], 2: []}, (2, 0, 3)
    last = rig.t
    while True:
        busy = sent[0] < len(out[0]) or sent[3] < len(out[3]) or len(got[1]) < n_rx
        spi_todo = sent[2] < len(out[2]) and (busy or not endless)
        if not busy and not spi_todo and len(got[2]) == sent[2]:
            return got, sent
        v = chip.read_reg(STATUS)[0]
        if v & 0xF0:
            raise Fail("overrun, channel " + ", ".join(str(k) for k in range(4) if v >> (4 + k) & 1))
        moved = False
        for k in (1, 2):
            if v >> (8 + k) & 1:
                got[k].append(chip.read_reg(CHAN + 2 * k + 1)[0] & 0xFF)
                moved = True
        for k in order:
            if v >> (12 + k) & 1 or sent[k] >= len(out[k]) or k == 2 and (
                    not spi_todo or sent[2] - len(got[2]) >= 4):
                continue
            chip.write_reg(CHAN + 2 * k + 1, out[k][sent[k]])
            sent[k] += 1
            moved = True
        if moved:
            last = rig.t
        elif rig.t - last > STALL * rig.h:
            raise Fail("nothing moved any more")


def four_run(net, n=2000, h=FAST, seed=0, spi=None):
    """spi: number of SPI bytes, or None for as many as fit while the rest run."""
    rng = random.Random(f"four {seed}")
    m = spi or 400000
    out = {0: rng.randbytes(n), 2: rng.randbytes(m), 3: rng.randbytes(n)}
    back, reply = rng.randbytes(n), rng.randbytes(m)
    rig = Rig(h, seed)
    r = dict(ok=False, why="", rates={}, falls=0, clocks=0)
    try:
        chip = petrichip.Chip(rig)
        chip.load(list(net.a.words))
        rig.cs_once, rig.i2c_bytes = not net.loose, n
        L.sim_peers(rig.s, UTX | URX | SPID | I2C)
        L.sim_uart_dec(rig.s, net.B)
        L.sim_spi_dev(rig.s, reply, m)
        for k in out:
            chip.write(k, out[k][:4])
        chip.start()
        rig.live()
        t0 = rig.t
        L.sim_uart_send(rig.s, back, n, rig.t + frame(8, h) + int(rng.random() * 10 * net.B), 10 * net.B, net.B, 0, 0)
        got, sent = status_host(chip, rig, net, out, n, spi is None)
        r["clocks"] = rig.t - t0
        rig.run(6 * max(net.P.values()) + 200)
        for what, g, want in (("UART in", bytes(got[1]), back), ("SPI replies", bytes(got[2]), reply[:sent[2]]),
                              ("UART out", rig.log(0)[0], out[0]), ("MOSI", rig.log(2)[0], out[2][:sent[2]]),
                              ("I2C", rig.log(4)[0], out[3])):
            same(what, g, want)
        r["falls"] = rig.stat(2, 2)
        if rig.stat(0, 0) or rig.stat(0, 1):
            raise Fail("UART out: gap or bad bit")
        if (rig.stat(4, 3), rig.stat(4, 4)) != (1, 1):
            raise Fail("I2C stopped early")
        if not net.loose and r["falls"] != 1:
            raise Fail("chip select rose inside the transfer")
        names = [p or "" for p in net.a.symbols["places"]]
        if chip.faults() or any(names[p].endswith(("ERR",)) for p in chip.tokens()):
            raise Fail("fault or error place")
        r["rates"] = {"UART out": rate(rig.log(0)[1]), "UART in": 5e6 / net.B, "SPI": rate(rig.log(2)[1]),
                      "I2C": rate(rig.log(4)[1])}
        r["ok"] = True
    except Fail as e:
        r["why"] = str(e)
    finally:
        rig.close()
    return r
