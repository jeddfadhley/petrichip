"""Round 5 hidden test for sle44xx: the chip is the reader (interface device)
of an SLE 4442 synchronous memory card.

Spec: Siemens/Infineon "SLE 4432/SLE 4442 Intelligent 256-Byte EEPROM" data
sheet ("Transmission Protocol": Reset and Answer-to-Reset, Command Mode,
Outgoing Data Mode, Processing Mode, Break; "Commands"; "AC
Characteristics"), and ISO/IEC 7816-10 (synchronous cards, answer to reset).
See NOTES.md for what was decided where the spec was not at hand.

The reader drives RST and CLK (outputs only) and drives I/O open-drain; the
card (peers(), and inside synth()) drives I/O during the answer to reset,
outgoing data and processing.
"""
import heapq
from itertools import groupby

DECODER = "sle44xx"
RST_BIT, CLK_BIT, IO_BIT = 8, 9, 0          # uo_out[0], uo_out[1], uio[0]
CHANNELS = {"rst": RST_BIT, "clk": CLK_BIT, "io": IO_BIT}
OPTIONS = {}
STACK = ()
ANNOTATION = "cmd_data"
SAMPLERATE = 50e6
US = 50                                     # clocks per microsecond
# Worst case: 33 ATR pulses + 16 x 26 command-entry pulses + a full main-memory
# read (2049) + a read from >= 0xF0 (129) + 14 x 255 processing pulses = 6197
# CLK pulses; at the spec's slowest clock (7 kHz, 7143 clocks) that is 44.3 M
# clocks. Two times margin, rounded up.
MAX_CLOCKS = 100_000_000
TAIL_CLOCKS = 10_000

N_MESSAGES = 12

# --- the spec's numbers (data sheet "AC Characteristics"), in chip clocks ---
T_HIGH = 9 * US        # CLK high >= 9 us
T_LOW = 9 * US         # CLK low  >= 9 us
T_PERIOD = 20 * US     # f_CLK <= 50 kHz
T_SU = 1 * US          # I/O (and RST) setup to CLK rising edge >= 1 us
T_HD = 1 * US          # I/O (and RST) hold after CLK falling edge >= 1 us
T_D = 2 * US           # card model: data out 2 us after CLK falling (spec: <= 2.5 us)

READ_MAIN, READ_SEC, COMPARE, READ_PROT = 0x30, 0x31, 0x33, 0x34
UPD_MAIN, UPD_SEC, WR_PROT = 0x38, 0x39, 0x3C
# card model: processing length in CLK pulses (erase+write, write only, compare)
PROC_CLOCKS = {UPD_MAIN: 255, UPD_SEC: 255, WR_PROT: 124, COMPARE: 2}
ATR = [0xA2, 0x13, 0x10, 0x91]
MAIN = ATR + [(i * 0x4D + 0x1B) & 0xFF for i in range(4, 256)]
SECURITY = [0x07, 0x00, 0x00, 0x00]
PROTECTION = [0xFF, 0xFF, 0xFF, 0xFF]


# ------------------------------------------------------------------ messages
def _byte(rng):
    return rng.choice([0x00, 0xFF, rng.randrange(256), rng.randrange(256)])


def messages(rng):
    n = rng.randint(10, 16)
    msgs = [
        {"cmd": READ_MAIN, "addr": rng.choice([0x00, rng.randrange(0x10)]), "data": _byte(rng)},
        {"cmd": READ_MAIN, "addr": rng.choice([0xFF, rng.randrange(0xF0, 0x100)]), "data": _byte(rng)},
        {"cmd": READ_SEC, "addr": _byte(rng), "data": _byte(rng)},
        {"cmd": READ_PROT, "addr": _byte(rng), "data": _byte(rng)},
        {"cmd": COMPARE, "addr": rng.randint(1, 3), "data": _byte(rng)},
        {"cmd": UPD_MAIN, "addr": rng.choice([0x00, 0xFF]), "data": _byte(rng)},
        {"cmd": UPD_SEC, "addr": rng.randint(0, 3), "data": _byte(rng)},
        {"cmd": WR_PROT, "addr": rng.randint(0, 31), "data": _byte(rng)},
    ]
    while len(msgs) < n:
        c = rng.choice([READ_SEC, READ_PROT, COMPARE, UPD_MAIN, UPD_MAIN, UPD_SEC, WR_PROT])
        addr = {COMPARE: rng.randint(1, 3), UPD_SEC: rng.randint(0, 3),
                WR_PROT: rng.randint(0, 31)}.get(c, _byte(rng))
        msgs.append({"cmd": c, "addr": addr, "data": _byte(rng)})
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    return 24          # control, address, data: 3 bytes of command entry


def expected(msgs):
    out = []
    for m in msgs:
        c, a, d = m["cmd"], m["addr"], m["data"]
        out.append({
            READ_MAIN: f"read main memory, addr {a:02x}",
            READ_SEC: "read security memory",
            COMPARE: f"compare verification data, addr {a:02x}, data {d:02x}",
            READ_PROT: f"read protection memory, addr {a:02x}",
            UPD_MAIN: f"update main memory, addr {a:02x}, data {d:02x}",
            UPD_SEC: f"update security memory, addr {a:02x}, data {d:02x}",
            WR_PROT: f"write protection memory, addr {a:02x}, data {d:02x}",
        }[c])
    return out


# ---------------------------------------------------------------- card model
def _bits(data):
    return [(b >> i) & 1 for b in data for i in range(8)]       # LSB first


class Card:
    """SLE 4442 behaviour on its pins (data sheet "Transmission Protocol").
    observe() is called at every change of the wires; the card's I/O
    changes come back through self.pending as (time, level)."""

    def __init__(self):
        self.rst = self.clk = 0
        self.io = 1
        self.mode = "off"            # before the first reset
        self.pending = []
        self.problems = []
        self.cmd = []
        self.rst_clk = False

    def drive(self, t, level):
        self.pending.append((t + T_D, level))

    def observe(self, t, rst, clk, io):
        prst, pclk, pio = self.rst, self.clk, self.io
        self.rst, self.clk, self.io = rst, clk, io
        us = t / US
        if rst and not prst:                                  # reset or break
            if self.mode in ("proc", "armed") and self.op == "proc":
                self.problems.append(f"RST raised during processing at {us:.1f} us (write aborted)")
            self.mode, self.rst_clk = "reset", False
            self.drive(t, 1)
            return
        if prst and not rst:
            if self.mode == "reset" and self.rst_clk:         # answer to reset
                self.mode, self.out, self.idx, self.extra = "atr", _bits(ATR), 0, 0
                self.drive(t, self.out[0])
            else:                                             # break
                self.mode = "idle" if self.mode != "off" else "off"
            return
        if rst:
            if clk and not pclk:
                self.rst_clk = True
            return
        if clk and not pclk:                                  # rising: card samples
            if self.mode == "cmd":
                self.cmd.append(io)
            return
        if pclk and not clk:                                  # falling: card outputs
            if self.mode in ("atr", "out"):
                self.idx += 1
                if self.idx >= len(self.out) + self.extra:
                    self.drive(t, 1)
                    self.mode = "idle"
                elif self.idx < len(self.out):
                    self.drive(t, self.out[self.idx])
            elif self.mode == "proc":
                self.n += 1
                if self.n >= self.m:
                    self.drive(t, 1)
                    self.mode = "idle"
            elif self.mode == "armed":
                self.start_op(t)
            return
        if clk and pclk and io != pio:                        # I/O edge with CLK high
            if self.mode in ("out", "proc", "armed"):
                return
            if not io:                                        # start condition
                if self.mode == "off":
                    self.problems.append(f"command start at {us:.1f} us before any reset")
                    return
                if self.mode == "atr":
                    self.problems.append(f"command start at {us:.1f} us before the 32 ATR bits were read")
                self.mode, self.cmd = "cmd", []
            elif self.mode == "cmd":                          # stop condition
                if len(self.cmd) != 25:
                    self.problems.append(f"stop at {us:.1f} us after {len(self.cmd) - 1} command bits, not 24")
                    self.mode = "idle"
                    return
                b = self.cmd[:24]
                self.ctrl, self.addr, self.data = [sum(b[8 * k + i] << i for i in range(8)) for k in range(3)]
                self.mode = "armed"
                self.op = "proc" if self.ctrl in PROC_CLOCKS else "out"

    def start_op(self, t):
        c, a = self.ctrl, self.addr
        if c in PROC_CLOCKS:
            self.mode, self.n, self.m = "proc", 0, PROC_CLOCKS[c]
            self.drive(t, 0)
            return
        data = {READ_MAIN: MAIN[a:], READ_SEC: SECURITY, READ_PROT: PROTECTION}.get(c)
        if data is None:
            self.mode = "idle"
            return
        self.mode, self.out, self.idx, self.extra = "out", _bits(data), 0, 1
        self.drive(t, self.out[0])


class _Peer:
    """The card as a bench GPIO device: pulls uio[0] low when it outputs 0."""

    def __init__(self):
        self.card, self.t, self.low, self.last = Card(), 0, False, None

    def step(self, wires):
        self.t += 1
        st = ((wires >> RST_BIT) & 1, (wires >> CLK_BIT) & 1, (wires >> IO_BIT) & 1)
        if st != self.last:
            self.last = st
            self.card.observe(self.t, *st)
        if self.card.pending:
            keep = []
            for when, lvl in self.card.pending:
                if when <= self.t:
                    self.low = not lvl
                else:
                    keep.append((when, lvl))
            self.card.pending = keep
        return (1 << IO_BIT) if self.low else 0


def peers(bench):
    bench.gpio(_Peer())


# -------------------------------------------------------------- waveforms
def _simulate(changes, end):
    """changes: reader (t, rst, clk, io_drive) change points, increasing t.
    Runs the card on the wired-AND I/O; returns the samples."""
    card = Card()
    heap, seq = [], 0
    for t, r, c, i in changes:
        heap.append((t, 0, seq, (r, c, i)))
        seq += 1
    heapq.heapify(heap)
    rd = (0, 0, 1)
    cio = 1
    wire = (0, 0, 1)
    out = [(0, wire)]
    while heap:
        t = heap[0][0]
        while heap and heap[0][0] == t:
            _, kind, _, v = heapq.heappop(heap)
            if kind == 0:
                rd = v
            else:
                cio = v
        new = (rd[0], rd[1], rd[2] & cio)
        if new != wire:
            wire = new
            out.append((t, wire))
            card.observe(t, *wire)
            for when, lvl in card.pending:
                heapq.heappush(heap, (when, 1, seq, lvl))
                seq += 1
            card.pending = []
    samples = []
    for k, (t, (r, c, i)) in enumerate(out):
        nxt = out[k + 1][0] if k + 1 < len(out) else end
        samples.extend([(r << RST_BIT) | (c << CLK_BIT) | (i << IO_BIT)] * (nxt - t))
    return samples


class _Reader:
    def __init__(self, high=500, low=500, io_at=250, msb_first=False):
        self.t, self.st, self.ch = 0, [0, 0, 1], []
        self.high, self.low, self.io_at, self.msb = high, low, io_at, msb_first

    def set(self, rst=None, clk=None, io=None):
        for k, v in enumerate((rst, clk, io)):
            if v is not None:
                self.st[k] = v
        self.ch.append((self.t, *self.st))

    def wait(self, n):
        self.t += n

    def pulse(self, io_during_high=None):
        """One CLK pulse from the start of a low phase: I/O may change at
        io_at into the low phase (done by the caller), CLK rises at `low`."""
        self.wait(self.low - self.io_at)
        self.set(clk=1)
        if io_during_high is not None:
            self.wait(self.io_at)
            self.set(io=io_during_high)
            self.wait(self.high - self.io_at)
        else:
            self.wait(self.high)
        self.set(clk=0)

    def low_phase_io(self, io):
        self.wait(self.io_at)
        self.set(io=io)

    def reset_atr(self):
        self.wait(1000)
        self.set(rst=1)
        self.wait(self.io_at)
        self.pulse()                          # CLK pulse while RST high
        self.wait(self.io_at)
        self.set(rst=0)
        self.wait(self.low - self.io_at)
        for _ in range(32):
            self.pulse_from_low()

    def pulse_from_low(self):
        self.wait(self.io_at)
        self.pulse()

    def command(self, c, a, d):
        self.wait(self.io_at)                 # I/O is high (released) here
        self.pulse(io_during_high=0)          # start condition
        for byte in (c, a, d):
            bits = [(byte >> i) & 1 for i in range(8)]
            if self.msb:
                bits.reverse()
            for b in bits:
                self.low_phase_io(b)
                self.pulse()
        self.low_phase_io(0)
        self.pulse(io_during_high=1)          # stop condition

    def clocks(self, n):
        for _ in range(n):
            self.pulse_from_low()

    def brk(self):
        self.wait(self.io_at)
        self.set(rst=1)
        self.wait(self.low)
        self.set(rst=0)


def _build(msgs, atr=True, proc_break=False, **kw):
    r = _Reader(**kw)
    if atr:
        r.reset_atr()
    for m in msgs:
        c, a, d = m["cmd"], m["addr"], m["data"]
        r.wait(2000)
        r.command(c, a, d)
        if c in PROC_CLOCKS:
            if proc_break and PROC_CLOCKS[c] > 2:
                r.clocks(1)
                r.brk()
            else:
                r.clocks(PROC_CLOCKS[c])
        else:
            n = {READ_MAIN: 256 - a}.get(c, 4)
            r.clocks(8 * n + 1)
    r.wait(TAIL_CLOCKS)
    return _simulate(r.ch, r.t)


def synth(msgs):
    return _build(msgs)


# ------------------------------------------------------------------ limits
def _edges(samples):
    """(t, rst, clk, io) at t = 0 and at every change of those three bits."""
    mask = (1 << RST_BIT) | (1 << CLK_BIT) | (1 << IO_BIT)
    ev, t = [], 0
    last = None
    for v, g in groupby(samples, key=lambda s: s & mask):
        if v != last:
            ev.append((t, (v >> RST_BIT) & 1, (v >> CLK_BIT) & 1, (v >> IO_BIT) & 1))
            last = v
        t += sum(1 for _ in g)
    return ev, t


def limits(samples, msgs):
    ev, n = _edges(samples)
    probs = []

    def bad(s):
        if len(probs) < 20:
            probs.append(s)

    rises = [t for k, (t, r, c, i) in enumerate(ev) if k and c and not ev[k - 1][2]]
    falls = [t for k, (t, r, c, i) in enumerate(ev) if k and not c and ev[k - 1][2]]
    # AC characteristics: CLK high >= 9 us, CLK low >= 9 us, f_CLK <= 50 kHz.
    fi = 0
    for k, tr in enumerate(rises):
        while fi < len(falls) and falls[fi] <= tr:
            fi += 1
        tf = falls[fi] if fi < len(falls) else n
        if tf - tr < T_HIGH:
            bad(f"CLK high {(tf - tr) / US:.2f} us at {tr / US:.1f} us (spec >= 9 us)")
        if k + 1 < len(rises):
            if rises[k + 1] - tr < T_PERIOD:
                bad(f"CLK period {(rises[k + 1] - tr) / US:.2f} us at {tr / US:.1f} us "
                    f"(spec f_CLK <= 50 kHz, period >= 20 us)")
            if rises[k + 1] - tf < T_LOW:
                bad(f"CLK low {(rises[k + 1] - tf) / US:.2f} us at {tf / US:.1f} us (spec >= 9 us)")
    # AC characteristics: I/O and RST setup (>= 1 us before CLK rises) and
    # hold (>= 1 us after CLK falls); start/stop I/O edges inside CLK high
    # keep the same distance from both CLK edges.
    import bisect
    for k in range(1, len(ev)):
        t, r, c, i = ev[k]
        _, pr, pc, pi = ev[k - 1]
        for name, changed in (("I/O", i != pi), ("RST", r != pr)):
            if not changed:
                continue
            if c != pc:
                bad(f"{name} changes on the same clock as CLK at {t / US:.1f} us")
                continue
            if c:
                if name == "RST":
                    bad(f"RST changes while CLK is high at {t / US:.1f} us")
                    continue
                j = bisect.bisect_right(rises, t) - 1
                f = bisect.bisect_right(falls, t)
                if j >= 0 and t - rises[j] < T_SU:
                    bad(f"I/O edge {(t - rises[j]) / US:.2f} us after CLK rise at {t / US:.1f} us "
                        f"(start/stop needs >= 1 us)")
                if f < len(falls) and falls[f] - t < T_HD:
                    bad(f"I/O edge {(falls[f] - t) / US:.2f} us before CLK fall at {t / US:.1f} us "
                        f"(start/stop needs >= 1 us)")
            else:
                f = bisect.bisect_right(falls, t) - 1
                j = bisect.bisect_right(rises, t)
                if f >= 0 and t - falls[f] < T_HD:
                    bad(f"{name} changes {(t - falls[f]) / US:.2f} us after CLK fall at "
                        f"{t / US:.1f} us (hold >= 1 us)")
                if j < len(rises) and rises[j] - t < T_SU:
                    bad(f"{name} changes {(rises[j] - t) / US:.2f} us before CLK rise at "
                        f"{t / US:.1f} us (setup >= 1 us)")
    # Transmission protocol: reset + ATR before the first command, no break
    # during processing, the last write's processing clocked to its end.
    card = Card()
    for t, r, c, i in ev[1:]:
        card.observe(t, r, c, i)
        card.pending = []
    for p in card.problems:
        bad(p)
    if card.mode in ("proc", "armed", "cmd"):
        bad(f"trace ends inside {'processing' if card.mode != 'cmd' else 'a command entry'} "
            f"(clock the card until it releases I/O)")
    return probs


# ------------------------------------------------------------------ broken
def _msb_first(msgs):
    return _build(msgs, msb_first=True)


def _clock_100khz(msgs):
    return _build(msgs, high=250, low=250, io_at=125)


def _processing_break(msgs):
    return _build(msgs, proc_break=True)


def _no_reset(msgs):
    return _build(msgs, atr=False)


def _late_data(msgs):
    return _build(msgs, io_at=480)            # I/O set 0.4 us before CLK rises


BROKEN = {
    "msb_first": _msb_first,
    "clock_100khz": _clock_100khz,
    "processing_break": _processing_break,
    "no_reset_atr": _no_reset,
    "setup_0u4": _late_data,
}
