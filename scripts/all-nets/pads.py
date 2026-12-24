"""The shipped pad wrapper and the Python model, side by side on every clock.

PadModel has the interface of sw/petri/model.py, so the project's own tests can
drive it. Behind it sit the model and tt_um_petrichip.v under Verilator. Both get
the same 16 input pins. The host is an SPI master on ui_in[4:6] and uo_out[7]:
every host access is a frame on those pads, SCK at clk / 8. The model has no SPI
port, so it gets each word on the clock at which the chip's SPI block hands it over
(hw/src/spi_host.ml: 2 clocks after the edge that samples SCK high, 3 for a read)."""
import ctypes as ct
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(ROOT, "build", "all-nets")
LIB = os.path.join(BUILD, "liballnets.dylib" if sys.platform == "darwin" else "liballnets.so")
sys.path[:0] = [os.path.join(ROOT, "host"), os.path.join(ROOT, "sw"), os.path.join(ROOT, "sw", "tests")]
from petri import asm, config as C, image_layout, regmap  # noqa: E402
import petri.model as real_model  # noqa: E402
import petrichip  # noqa: E402
import test_nets as TN  # noqa: E402

SHIP = C.PRESETS["feat-safe"]
RM, LAY = regmap(SHIP), image_layout(SHIP)
STREAM = {RM["ROW_DATA"]} | {RM["CHAN"] + 2 * k + 1 for k in range(SHIP.channels)}
H = 4                                   # clocks per half period of SCK
CS, SCK, MOSI = 1 << 12, 1 << 13, 1 << 14


def build():
    src = [os.path.join(ROOT, "src", "tt_um_petrichip.v"), os.path.join(ROOT, "src", "petrichip_core.v"),
           os.path.join(HERE, "sim.cpp")]
    if os.path.exists(LIB) and os.path.getmtime(LIB) > max(map(os.path.getmtime, src)):
        return
    os.makedirs(BUILD, exist_ok=True)
    subprocess.run(["nice", "-n", "10", "verilator", "--cc", "--build", "-j", "1", "-O3", "-Wno-fatal", "-Wno-lint",
                    "--top-module", "tt_um_petrichip", "-CFLAGS", "-O3 -fPIC -std=c++17",
                    "-MAKEFLAGS", "OPT_FAST=-O3 OPT_SLOW=-O1", "--x-assign", "fast", "--x-initial", "fast",
                    "--no-timing", "--lib-create", "anlib", "--Mdir", BUILD, *src],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    made = [p for p in (os.path.join(BUILD, "libanlib" + x) for x in (".dylib", ".so")) if os.path.exists(p)]
    os.replace(made[0], LIB)


build()
L = ct.CDLL(LIB)
L.an_new.restype = ct.c_void_p
L.an_step.restype = ct.c_uint32
L.an_step.argtypes = [ct.c_void_p, ct.c_int, ct.c_int]
L.an_free.argtypes = [ct.c_void_p]
L.an_reset.argtypes = [ct.c_void_p, ct.c_int, ct.c_int]
L.an_frame.argtypes = [ct.c_void_p, ct.c_int, ct.c_int, ct.c_int, ct.c_char_p, ct.c_int, ct.c_void_p]


class Differ(Exception):
    """The chip and the model do not agree."""


class Frame:
    """One SPI frame. pins[k] is (CS_N, SCK, MOSI) at its clock k; on[k] is what happens then."""

    def __init__(self, addr, words=None, n=0, done=None, bare=False):
        self.addr, self.rd, self.words, self.done = addr, words is None, words, done
        self.n = n if self.rd else len(words)
        self.k, self.model, self.chip, self.op, self.bare = 0, [], [0] * self.n, None, bare
        data = (0x80 if self.rd else 0) | addr
        for w in words or [0] * n:
            data = data << 16 | w
        bits = 8 + 16 * self.n
        self.pins, self.on = [0] * H, {}
        for b in range(bits):
            m = MOSI if data >> (bits - 1 - b) & 1 else 0
            if self.rd and b >= 8:
                self.on[len(self.pins) + H - 1] = ("bit", (b - 8) // 16)
            self.pins += [m] * H + [m | SCK] * H
            up = len(self.pins) - H                         # the clock that samples SCK high
            if b % 16 == 7:                                 # the command or a word is complete
                if b > 7:
                    self.on[up + 2] = ("word", (b - 23) // 16)
                if self.rd and b < bits - 1:
                    self.on[up + 3] = ("latch", (b - 7) // 16)
        # bare: chip select belongs to somebody else and stays low
        self.pins += [0] * H + ([] if bare else [CS] * H)

    def reg(self, w):
        return self.addr if self.addr in STREAM else self.addr + w


# How the next chips are started, and what the controls spoil. See run.py.
class Setup:
    flip = None                 # (word, bit): wrong in the rows that the chip is sent
    chip = model = None         # another image for one side
    Model = real_model.Model
    idle = 0xFFFF               # input levels before the net starts
    watch = False               # an idle host keeps reading MARK and counter 0 while the net runs
    shared = False              # pin 12 is also an input of the net: the host is quiet after the start


class Link:
    """The pads as host/petrichip.py wants them, while the net is stopped."""

    def __init__(self, rtl):
        self.rtl = rtl

    def reset(self):
        L.an_reset(self.rtl, Setup.idle >> 8 & 0x8F | 0x10, Setup.idle & 0xFF)

    def transfer(self, tx):
        rx = ct.create_string_buffer(len(tx))
        L.an_frame(self.rtl, Setup.idle >> 8, Setup.idle & 0xFF, H, bytes(tx), len(tx), rx)
        return rx.raw


made = []                       # every PadModel since the list was cleared


def pad_model(Base):
    class PadModel(Base):
        def __init__(self, cfg=None, trace=False):
            super().__init__(SHIP)
            self.rtl, self.compared, self.queue, self.frame = None, 0, [], None
            self.got = [[] for _ in range(SHIP.channels)]
            self.pushing = [0] * SHIP.channels
            self.reading = set()
            self.drain, self.last_in, self.shared, self.words = True, Setup.idle, False, None
            self.fired_ever, self.selectable, self.looks = 0, True, 0
            made.append(self)

        # ---- load: the host library on the pads, then the start, clock by clock
        def load(self, words, run=True):
            assert len(words) == LAY["_end"], "not an image for the shipped chip"
            self.words = list(words)
            chip = list(Setup.chip or words)
            if Setup.flip:
                chip[Setup.flip[0]] ^= 1 << Setup.flip[1]
            self.rtl = L.an_new()
            petrichip.Chip(Link(self.rtl)).load(chip)
            super().load(Setup.model or words, run=False)
            for _ in range(8):
                self.step(self.idle_pins())
            if run:
                self.start()
            return self

        def idle_pins(self):
            return Setup.idle & ~(self.pin_oe & ~self.pin_out & 0xFF)

        def start(self):
            """Returns on the clock before the net's first."""
            self.host_write(RM["CTRL"], [C.CTRL_RUN])
            while self.queue or self.writes_left() or (Setup.shared and self.frame):
                self.step(self.idle_pins())
            self.shared = Setup.shared

        # ---- the host: one frame at a time
        def host_write(self, addr, words):
            self.queue.append(("write", addr, list(words)))

        def host_read(self, addr, n):
            out = []
            self.queue.append(("read", addr, n, out))
            return out

        def send(self, frame):
            assert self.frame is None and not self.queue, "the host is in the middle of a frame"
            self.frame = frame

        def reg_write(self, addr, value):
            """What a test calls for a host write."""
            k, odd = divmod(addr - RM["CHAN"], 2)
            if 0 <= k < SHIP.channels and odd:
                self.pushing[k] += 1
                self.queue.append(("push", k, value))
            else:
                self.host_write(addr, [value])

        def writes_left(self):
            f = self.frame
            return any(q[0] == "write" for q in self.queue) or \
                bool(f and not f.rd and f.k <= max(f.on, default=0) and f.addr not in STREAM)

        def next_frame(self):
            """Received bytes first, then the queue in order. A byte waits for room in
            its FIFO. The host asks the model for that, where a real one polls."""
            if self.drain and self.run:
                for k, ch in enumerate(self.chans):
                    if ch.rx:
                        self.reading.add(k)
                        return Frame(RM["CHAN"] + 2 * k + 1, n=len(ch.rx),
                                     done=lambda ws, k=k: (self.got[k].extend(ws), self.reading.discard(k)))
            if Setup.watch and self.run and self.drain and not self.queue:
                self.looks += 1
                return Frame(RM["MARK"], n=2) if self.looks % 2 else Frame(RM["COUNTER"], n=1)
            full = set()
            for i, q in enumerate(self.queue):
                if q[0] == "push":
                    room = SHIP.fifo_depth - len(self.chans[q[1]].tx)
                    if q[1] in full or room <= 0:
                        full.add(q[1])
                        continue
                    j = i
                    while j < len(self.queue) and j - i < room and self.queue[j][:2] == q[:2]:
                        j += 1
                    vs = [x[2] for x in self.queue[i:j]]
                    del self.queue[i:j]
                    return Frame(RM["CHAN"] + 2 * q[1] + 1, vs)
                if full:
                    return None
                del self.queue[i]
                return Frame(q[1], q[2]) if q[0] == "write" else Frame(q[1], n=q[2], done=q[3].extend)

        # ---- one clock of both
        def step(self, pins_in=None):
            pins = self.last_in if pins_in is None else pins_in
            f = self.frame
            if f is None and not self.shared and (self.queue or self.drain and self.run):
                f = self.frame = self.next_frame()
            if self.frame and self.frame.k == 0 and not self.selectable:
                raise RuntimeError("a frame needs chip select to have been high before it")
            act = None
            if f:
                if f.bare and self.shared and pins & CS:
                    raise RuntimeError("chip select rose inside a frame that does not own it")
                pins = pins & ~(CS | SCK | MOSI) | f.pins[f.k]
                act = f.on.get(f.k)
                f.k += 1
                if act:
                    self.host_event(f, *act)
            elif self.shared:
                pins &= ~(SCK | MOSI)
            else:
                pins = pins & ~(SCK | MOSI) | CS
            r = Base.step(self, pins)
            o = L.an_step(self.rtl, pins >> 8 & 0xFF, pins & 0xFF)
            self.compared += 1
            self.fired_ever |= r.fired
            self.last_in = pins
            self.selectable = bool(pins & CS) or self.selectable and not self.frame
            want = r.pins_out >> 8 & 0x7F | (r.pins_out & 0xFF) << 8 | (r.oe & 0xFF) << 16
            if o & 0xFFFF7F != want:
                raise Differ(f"clock {self.compared}: pads uo_out[6:0], uio_out, uio_oe = {o & 0x7F:02x} "
                             f"{o >> 8 & 0xFF:02x} {o >> 16:02x}, model {want & 0x7F:02x} "
                             f"{want >> 8 & 0xFF:02x} {want >> 16:02x}")
            if act and act[0] == "bit":
                f.chip[act[1]] = f.chip[act[1]] << 1 | o >> 7 & 1
            if f and f.k == len(f.pins):
                self.frame = None
                if f.rd:
                    if f.chip != f.model:
                        raise Differ(f"clock {self.compared}: register 0x{f.addr:02x} reads {f.chip}, model {f.model}")
                    if f.done:
                        f.done(f.chip)
            return r

        def host_event(self, f, what, w):
            """A word reaches the model."""
            if what == "latch":
                n = len(self._pending)
                f.model.append(self.reg_read(f.reg(w)))
                f.op = self._pending[n:]                    # its side effect waits for the last bit
                del self._pending[n:]
            elif what == "word" and f.rd:
                self._pending += f.op
            elif what == "word":
                super().reg_write(f.reg(w), f.words[w])
                if f.addr in STREAM and f.addr != RM["ROW_DATA"]:
                    self.pushing[(f.addr - RM["CHAN"]) // 2] -= 1

        # ---- the end: stop, then read everything the host can see
        def finish(self):
            """Returns the rows that the chip says have fired (FIRED)."""
            self.drain = False
            while self.frame:
                self.step()
            self.queue, self.shared = [], False
            self.host_write(RM["CTRL"], [0])
            self.host_read(RM["CTRL"], 4)                   # CTRL, STATUS, MARK
            self.host_read(RM["PIN_OUT"], 2)
            self.host_read(RM["COUNTER"], SHIP.counters)
            for k in range(SHIP.channels):
                self.host_read(RM["CHAN"] + 2 * k, 1)       # FIFO flags
            fired = self.host_read(RM["FIRED"], SHIP.fired_words)
            self.host_read(RM["FAULT_INFO"], 1)
            while self.queue or self.frame:
                self.step()
            for k in range(SHIP.channels):                  # what is left in the receive FIFOs
                while self.chans[k].rx:
                    self.host_read(RM["CHAN"] + 2 * k + 1, len(self.chans[k].rx))
                    self.host_read(RM["CHAN"] + 2 * k, 1)
                    while self.queue or self.frame:
                        self.step()
            return sum(w << 16 * i for i, w in enumerate(fired))

        def close(self):
            if self.rtl:
                L.an_free(self.rtl)
                self.rtl = None

    return PadModel


class PadBench(TN.Bench):
    """test_nets.Bench with the host on the pads. A host call made by a test
    returns when its last word has landed. One made by a peer returns at once."""
    ticking = False

    def __init__(self, text, cfg=None, peers=()):
        super().__init__(text, SHIP, peers)

    def clock(self, n=1):
        for _ in range(n):
            self.ticking = True
            super().clock(1)
            self.ticking = False

    def push(self, ch, data):
        super().push(ch, data)
        while not self.ticking and self.m.pushing[ch]:
            self.clock()

    def token_clr(self, name):
        super().token_clr(name)
        while not self.ticking and self.m.writes_left():
            self.clock()

    def tx_len(self, ch):
        return len(self.m.chans[ch].tx) + self.m.pushing[ch]

    def rx_take(self, ch):
        while not self.ticking and (self.m.chans[ch].rx or ch in self.m.reading):
            self.clock()
        got, self.m.got[ch] = self.m.got[ch], []
        return got


def mutant(old, new):
    """The model with one line changed."""
    with open(real_model.__file__) as f:
        text = f.read()
    assert text.count(old) == 1, old
    spec = importlib.util.spec_from_loader("petri.model_changed", loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "petri"
    sys.modules["petri.model_changed"] = mod
    exec(compile(text.replace(old, new), "model_changed", "exec"), mod.__dict__)
    return mod.Model
