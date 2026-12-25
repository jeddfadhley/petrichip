"""A board around PetriChip: the chip at its pins, external devices, an SPI host.

    b = Bench("feat-safe")
    await b.load(open("my.pn").read())      # assemble, load over SPI, set RUN
    await b.send(0, [0x12, 0x34])           # bytes into channel 0's TX FIFO
    await b.run(1000)
    b.wires >> 8 & 1                        # the level of uo_out[0]

Everything the host does goes over the chip's SPI pads at clk/8, bit by bit,
so it takes the time it takes on the chip: about 200 clocks for one register
access and about 50,000 clocks (1 ms at 50 MHz) to load a net. After reset
pins 0-7 float and the outputs uo_out[0..6] (pins 8-14) are all low, or all high
after reset(start_high=True). They stay so until the host writes PIN_OUT or
PIN_OE; load() writes both at its end (manual, 5.3).

Host calls (all `async`):
    load(net, run=True)    net text, or a path ending in .pn. Returns the
                           assembly (symbol tables). setup() only.
    push(ch, byte)         one byte into channel ch's TX FIFO: one host word.
                           Dropped by the chip if the FIFO is full.
    send(ch, bytes)        push each byte, reading STATUS first when the FIFO
                           may be full. One host word per byte; reads are free.
    pop(ch)                read channel ch's RX FIFO (0 if empty)
    drain(ch, n)           n bytes from the RX FIFO, waiting for each
    status()               the STATUS register (manual, section 9.5)
    tx_empty(ch)           True when channel ch's TX FIFO is empty
    write(addr, value), write_burst(addr, values)
    read(addr), read_burst(addr, n)         any register; `b.rm` is the
                           register map (regmap(cfg)) of the preset
    run(n)                 n clocks
    run_until(cond, limit) until cond() is true, looked at on every clock
    reset(start_high=False)   reset again, before the first clock only. True
                           holds ui_in[7] high through reset, so pins 8-14
                           are high from clock 0. ui_in[7] is an ordinary
                           input again before clock 0
    b.cycles               clocks since reset. b.wires: pin levels now (bits
                           0-7 uio, 8-14 uo_out[0..6], 15 ui_in[7])

Devices: gpio(dev) on pins 0-7, ui(dev, bit) on ui_in[bit], monitor(dev).
Pins 0-7 have pull-ups, unless a device has a `pulldown` mask.
"""
import ctypes
import hashlib
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "sw"))
sys.path.insert(0, os.path.join(HERE, "..", "sw"))
from petri import Model, asm                                   # noqa: E402
from petri import config as C                                  # noqa: E402
from petri.config import PRESETS, regmap, row_fields           # noqa: E402

DEFAULT_PRESET = "feat-safe"
CS, SCK, MOSI, MISO = 1 << 4, 1 << 5, 1 << 6, 1 << 24
HOST_MASK = CS | SCK | MOSI
HALF = 4                                # SCK half period in clocks: clk / 8


# ------------------------------------------------------------------ the pads
def resolve(pin_out, pin_oe, dev_low, ui_drive, dev_high=0, pulldown=0):
    """(wires, uio_in, ui_in). Pins 0-7: the chip's drive, else a device's,
    else the pull-up (or pull-down). Pins 8-14: always the chip's output bit.
    The same rule as Round 5's bench."""
    chip = ((pin_out & pin_oe) | (~pin_oe & ~pulldown) | (dev_high & ~pin_oe)) & 0xFF
    uio = chip & ~dev_low & 0xFF
    wires = uio | (pin_out & 0x7F00) | ((ui_drive & 0x80) << 8)
    return wires, uio, ui_drive & 0xFF


def power_up_rows(cfg, seed=1):
    """What the row latches hold before the host writes them: unknown on the
    chip, fixed pseudo-random words here."""
    rng = random.Random(f"petri-powerup:{seed}")
    return [[rng.randrange(1 << 16) for _ in range(cfg.row_words)] for _ in range(cfg.rows)]


# ------------------------------------------------- the chip, plain: model.py
class PlainCore:
    """sw/petri/model.py behind the chip's SPI slave (hw/src/spi_host.ml).
    Slow; the reference for FastCore. Host-side differences between model.py
    and the chip follow the chip (drafts/DISCREPANCIES.md B1-B8)."""
    name = "plain"

    def __init__(self, cfg, seed=1):
        self.cfg, self.rm, self.seed = cfg, regmap(cfg), seed
        self.reset()

    def reset(self, start_high=False):
        """The chip as reset leaves it. start_high: ui_in[7] high through reset."""
        cfg = self.cfg
        m = self.m = Model(cfg)
        m.reset(start_high=start_high)
        for i, w in enumerate(power_up_rows(cfg, self.seed)):
            m.set_row(i, w)
        self.fifo = {self.rm["CHAN"] + 2 * k + 1: k for k in range(cfg.channels)}
        self.fired = range(self.rm["FIRED"], self.rm["FIRED"] + cfg.fired_words)
        self.sck = [0, 0, 0]
        self.cs, self.mosi = [0, 0], [0, 0]
        self.data_phase = self.bitcnt = self.rw = self.addr = self.load_pending = 0
        self.rx = self.tx = self.captured = self.valid = 0
        self.rowsel = self.wsel = 0
        self.arm = None
        self.last = None

    def close(self):
        pass

    def _read(self, a):
        m, cfg = self.m, self.cfg
        ids = {0x79: cfg.counters * 256 + cfg.channels, 0x7A: cfg.timed, 0x7B: cfg.rows,
               0x7C: cfg.places, 0x7D: cfg.fifo_depth, 0x7E: cfg.row_words, 0x7F: 0x5043}
        if a in ids:
            return ids[a]                                       # B8
        if a == self.rm["ROW_DATA"]:
            return 0                                            # B1
        if a == self.rm["ROW_SEL"]:
            return self.rowsel
        keep = list(m._pending)
        v = m.reg_read(a)
        m._pending = keep                                       # side effects: at rd_done
        return v & 0xFFFF

    def clock(self, ui, uio):
        m, rm = self.m, self.rm
        active = self.cs[1]
        rise = active and self.sck[1] and not self.sck[2]
        fall = active and not self.sck[1] and self.sck[2]
        rxn = (self.rx << 1 | self.mosi[1]) & 0xFFFF
        cmd_done = rise and not self.data_phase and self.bitcnt == 7
        word_done = rise and self.data_phase and self.bitcnt == 15
        wr, rd_done, a = word_done and not self.rw, word_done and self.rw, self.addr
        rd_load = self.load_pending
        if rd_load:
            rd = self._read(a)
            rdv = bool(a in self.fifo and m.chans[self.fifo[a]].rx)
        if rd_done and a in self.fifo and self.valid:           # B6
            m._pending.append(("RXPOP", self.fifo[a], 0))
        if rd_done and a in self.fired:                         # B5
            m.fired_sticky &= ~(self.captured << 16 * (a - self.fired[0]))
        arm, self.arm = self.arm, None
        row = None
        if a == rm["ROW_DATA"] and (wr or rd_done):
            if wr:
                row = (self.rowsel, self.wsel, rxn)
            self.wsel += 1
            if self.wsel >= self.cfg.row_words:
                self.wsel, self.rowsel = 0, (self.rowsel + 1) & 0xFF
        elif wr and a == rm["ROW_SEL"]:
            self.rowsel, self.wsel = rxn & 0xFF, 0              # B7
        elif wr:
            m.reg_write(a, rxn)
        r = m.step(ui << 8 | uio)
        self.last = r
        if arm and arm[0] < self.cfg.rows:                      # B2: one clock later
            w = list(m.row_words[arm[0]])
            w[arm[1]] = arm[2]
            m.set_row(arm[0], w)
        self.arm = row
        # the SPI slave's registers
        if not active:
            self.tx = 0
        elif rd_load:
            self.tx = rd
        elif fall and self.data_phase and self.bitcnt:
            self.tx = self.tx << 1 & 0xFFFF
        if rd_load:
            self.captured, self.valid = rd, rdv
        self.bitcnt = 0 if not active else self.bitcnt if not rise else 0 if cmd_done else (self.bitcnt + 1) & 15
        self.data_phase = bool(active and (self.data_phase or cmd_done))
        if rise:
            self.rx = rxn
        if cmd_done:
            self.rw, self.addr = rxn >> 7 & 1, rxn & 0x7F
        elif word_done and a != rm["ROW_DATA"] and a not in self.fifo:
            self.addr = (a + 1) & 0x7F
        self.load_pending = bool((cmd_done and rxn >> 7 & 1) or rd_done)
        self.sck = [ui >> 5 & 1, self.sck[0], self.sck[1]]
        self.cs = [1 - (ui >> 4 & 1), self.cs[0]]
        self.mosi = [ui >> 6 & 1, self.mosi[0]]

    def out(self):
        m = self.m
        return (m.pin_out & 0x7FFF) | (m.pin_oe & 0xFF) << 16 | (self.tx >> 15) << 24

    def run(self, ui, uio, n):
        """Up to n clocks with constant input pads, stopping after the first
        clock on which an output pad changed: (clocks run, output pads)."""
        was = self.out()
        for k in range(1, n + 1):
            self.clock(ui, uio)
            if self.out() != was:
                break
        return k, self.out()

    def state(self):
        m, r = self.m, self.last
        o = [m.marking, m.fired_sticky, m.pin_out, m.pin_oe, m.faults, int(m.run), m.fault_info,
             int(m.bp_hit), r.enabled, r.ready, *m.ages, *m.counters]
        for ch in m.chans:
            pack = lambda xs: sum(x << 8 * i for i, x in enumerate(reversed(xs)))   # noqa: E731
            o += [ch.sr, int(ch.overrun), len(ch.tx), len(ch.rx), pack(ch.tx), pack(ch.rx)]
        return o


# ------------------------------------------------- the chip, fast: petricore.c
FIELDS = ["IN", "OUT", "T0_IDX", "T0_VALID", "T0_POL", "T1_IDX", "T1_VALID", "T1_POL",
          "PG0_PIN", "PG0_MODE", "PG1_PIN", "PG1_MODE", "CG_CTR", "CG_MODE", "DG_MODE",
          "PA0_PIN", "PA0_MODE", "PA1_PIN", "PA1_MODE", "CA_CTR", "CA_MODE", "DA_CHAN",
          "DA_MODE", "DELAY"]
REGS = ["CTRL", "STATUS", "MARK", "TOKEN_SET", "TOKEN_CLR", "PIN_OUT", "PIN_OE", "PIN_IN",
        "COUNTER", "CHAN", "ROW_SEL", "ROW_DATA", "FIRED", "FAULT_INFO", "BP_PLACE", "BP_ROW"]
_lib = None


def library():
    """petricore.c compiled: the copy next to it (sandbox), else blind/build/."""
    global _lib
    if _lib is None:
        src = os.path.join(HERE, "petricore.c")
        path = os.path.join(HERE, "petricore.dylib")
        if not os.path.exists(path):
            tag = hashlib.sha256(open(src, "rb").read()).hexdigest()[:12]
            path = os.path.join(HERE, "..", "build", f"petricore-{tag}.dylib")
            if not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                tmp = f"{path}.{os.getpid()}"
                subprocess.run(["cc", "-O3", "-shared", "-fPIC", "-o", tmp, src], check=True)
                os.replace(tmp, path)
        L = ctypes.CDLL(path)
        L.core_new.restype = ctypes.c_void_p
        L.core_new.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_int]
        L.core_free.argtypes = [ctypes.c_void_p]
        L.core_run.restype = ctypes.c_int64
        L.core_run.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                               ctypes.c_int64, ctypes.c_int, ctypes.c_void_p]
        L.core_state.argtypes = L.core_counts.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        _lib = L
    return _lib


class FastCore:
    """petricore.c: the same behaviour as PlainCore (blind/judge/prove_fast.py).
    skip=False makes it step every clock."""
    name = "fast"

    def __init__(self, cfg, seed=1, skip=True):
        self.cfg, self.L, self.skip = cfg, library(), int(skip)
        rm, f = regmap(cfg), row_fields(cfg)
        par = [cfg.places, cfg.rows, cfg.timed, cfg.counters, cfg.channels, cfg.fifo_depth,
               int(cfg.lean), int(cfg.bridge), int(cfg.fault_capture), int(cfg.breakpoint),
               int(cfg.ctr_inc), int(cfg.start_high), cfg.row_words]
        par += [rm.get(n, -1) for n in REGS] + [f[n][0] for n in FIELDS]
        wid = [0] * (len(par) - len(FIELDS)) + [f[n][1] for n in FIELDS]
        flat = [w for r in power_up_rows(cfg, seed) for w in r]
        assert cfg.delay_bits == 16 and cfg.counter_bits == 8 and cfg.chan_bits == 8
        ints = ctypes.c_int * len(par)
        self._new = ints(*par), ints(*wid), (ctypes.c_uint16 * len(flat))(*flat)
        self._o = ctypes.c_uint32(0)
        self._ref = ctypes.byref(self._o)
        self._run = self.L.core_run
        self.c = None
        self.reset()

    def reset(self, start_high=False):
        self.close()
        self.c = self.L.core_new(*self._new, int(start_high))
        self.L.core_run(self.c, CS, 0xFF, 0, 0, self._ref)      # no clock: read the pads

    def close(self):
        if self.c:
            self.L.core_free(self.c)
            self.c = None

    def out(self):
        return self._o.value

    def run(self, ui, uio, n):
        k = self._run(self.c, ui, uio, n, self.skip, self._ref)
        return k, self._o.value

    def state(self):
        buf = (ctypes.c_uint64 * 256)()
        n = self.L.core_state(self.c, buf)
        return list(buf[:n])

    def counts(self):
        """(clocks stepped, clocks skipped)."""
        buf = (ctypes.c_uint64 * 2)()
        self.L.core_counts(self.c, buf)
        return buf[0], buf[1]


CORES = {"fast": FastCore, "plain": PlainCore}


# ----------------------------------------------------------------- the board
class Bench:
    def __init__(self, preset=None, core="fast"):
        name = preset or os.environ.get("PETRI_PRESET") or DEFAULT_PRESET
        self.cfg = PRESETS[name]
        self.rm = regmap(self.cfg)
        self.core = CORES[core](self.cfg) if isinstance(core, str) else core
        self.gpio_devs, self.ui_devs, self.monitors = [], [], []
        self.dev_low = self.dev_high = self.pulldown = self.ui_drive = 0
        self.spi = CS                   # the host's three wires, CS_N high
        self.cycles = 0
        self.clock_limit = None         # the runner stops a hand-in here
        self._on_host = None            # the host-word rule listens here
        self.start_high = False         # what the last reset() asked for
        self._power_up()

    def _power_up(self):
        # Reset is over and ui_in[7] is an ordinary input again (rtlcore.py
        # holds it for the clocks the chip needs). Pads idle, not recorded.
        for _ in range(4):
            k, self._out = self.core.run((self.ui_drive & ~HOST_MASK) | self.spi, 0xFF, 4)
        self.wires = self._resolve()[0]

    # ----- wiring (Round 5's calls) -----
    def gpio(self, dev):
        """A device on pins 0-7. dev.step(wires) is called on every clock and
        returns the pins it pulls low, or (low, high)."""
        self.gpio_devs.append(dev)
        self.pulldown |= getattr(dev, "pulldown", 0)
        return dev

    def ui(self, dev, ui_bit):
        """A device on ui_in[ui_bit]: dev.step(wires) returns its level."""
        if 4 <= ui_bit <= 6:
            raise ValueError("ui_in[4..6] are the host SPI's pads")
        self.ui_devs.append((dev, ui_bit))
        self.ui_drive |= 1 << ui_bit    # idle high until the device speaks
        return dev

    def monitor(self, dev):
        """dev.step(wires) on every clock, or dev.step_n(wires, n) for n equal
        clocks if it has that."""
        self.monitors.append(dev)
        return dev

    # ----- clocking -----
    def _resolve(self):
        o = self._out
        return resolve(o & 0x7FFF, o >> 16 & 0xFF, self.dev_low, self.ui_drive, self.dev_high,
                       self.pulldown)

    def _clocks(self, n):
        if self.clock_limit is not None:
            if self.cycles > self.clock_limit:
                raise TimeoutError(f"past the limit of {self.clock_limit} clocks")
            n = min(n, self.clock_limit + 1 - self.cycles)
        run, mons = self.core.run, self.monitors
        if self.gpio_devs or self.ui_devs:      # devices look at every clock
            for _ in range(n):
                self.wires, uio, ui = self._resolve()
                w = self.wires
                low = high = 0
                for d in self.gpio_devs:
                    r = d.step(w)
                    if isinstance(r, tuple):
                        low, high = low | r[0], high | r[1]
                    else:
                        low |= r
                drive = self.ui_drive
                for d, b in self.ui_devs:
                    drive = (drive & ~(1 << b)) | (d.step(w) << b)
                for d in mons:
                    d.step(w)
                _, self._out = run((ui & ~HOST_MASK) | self.spi, uio, 1)
                self.dev_low, self.dev_high, self.ui_drive = low & 0xFF, high & 0xFF, drive & 0xFF
                self.cycles += 1
            self.wires = self._resolve()[0]
            return
        while n > 0:
            self.wires, uio, ui = self._resolve()
            k, self._out = run((ui & ~HOST_MASK) | self.spi, uio, n)
            for d in mons:
                if hasattr(d, "step_n"):
                    d.step_n(self.wires, k)
                else:
                    for _ in range(k):
                        d.step(self.wires)
            self.cycles += k
            n -= k
        self.wires = self._resolve()[0]

    async def run(self, n):
        self._clocks(n)

    async def run_until(self, cond, limit=1_000_000):
        for _ in range(limit):
            if cond():
                return
            self._clocks(1)
        raise TimeoutError("condition not met")

    async def reset(self, start_high=False):
        """Reset the chip again. Only before the first clock. start_high=True
        holds ui_in[7] high through reset: pins 8-14 are then high from clock 0
        (manual, 5.3); otherwise they are low. A preset without the option
        ignores it."""
        if self.cycles:
            raise RuntimeError("bench.reset() must come before the first clock")
        self.start_high = bool(start_high)
        self.core.reset(self.start_high)
        self._power_up()

    # ----- the SPI host: mode 0, MSB first, clk / 8 -----
    def _xfer(self, addr, words, read):
        if self._on_host and not read:
            self._on_host(addr, words)
        bits = [(addr & 0x7F | (0x80 if read else 0)) >> i & 1 for i in range(7, -1, -1)]
        for w in words:
            bits += [w >> i & 1 for i in range(15, -1, -1)]
        got = 0
        self.spi = 0
        self._clocks(HALF)
        for b in bits:
            self.spi = MOSI if b else 0
            self._clocks(HALF)
            self.spi |= SCK
            self._clocks(1)
            got = got << 1 | (self._out >> 24 & 1)
            self._clocks(HALF - 1)
        self.spi &= ~SCK
        self._clocks(HALF)
        self.spi = CS
        self._clocks(HALF)
        n = len(words)
        return [got >> 16 * (n - 1 - i) & 0xFFFF for i in range(n)]

    async def write(self, addr, value):
        self._xfer(addr, [value & 0xFFFF], False)

    async def write_burst(self, addr, values):
        self._xfer(addr, [v & 0xFFFF for v in values], False)

    async def read(self, addr):
        return self._xfer(addr, [0], True)[0]

    async def read_burst(self, addr, n):
        return self._xfer(addr, [0] * n, True)

    # ----- host helpers -----
    async def load(self, net, run=True):
        if net.endswith(".pn") and "\n" not in net:
            net = open(net).read()
        a = asm.assemble_full(net, self.cfg)
        for addr, words in asm.image_writes(a.words, self.cfg):
            await self.write_burst(addr, words)
        if run:
            await self.write(self.rm["CTRL"], C.CTRL_RUN)
        return a

    def fifo(self, ch):
        return self.rm["CHAN"] + 2 * ch + 1

    async def status(self):
        return await self.read(self.rm["STATUS"])

    async def tx_empty(self, ch):
        return bool(await self.read(self.rm["CHAN"] + 2 * ch) & 0x100)

    async def push(self, ch, byte):
        await self.write(self.fifo(ch), byte)

    async def send(self, ch, data):
        for v in data:
            while (await self.status()) >> (12 + ch) & 1:
                pass
            await self.push(ch, v)

    async def pop(self, ch):
        return await self.read(self.fifo(ch))

    async def drain(self, ch, n):
        out = []
        while len(out) < n:
            while not (await self.status()) >> (8 + ch) & 1:
                pass
            out.append(await self.pop(ch))
        return out
