"""Round 5 hidden test for mdio (IEEE 802.3 Clause 22 management interface).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. Fill in every name below; the judge
(stranger/kit/r5common.py) and the selftest (stranger/kit/selftest.py) use
exactly these names.

Spec: IEEE Std 802.3-2022, Clause 22:
  22.2.2.13 MDC, 22.2.2.14 MDIO, 22.2.4.5 management frame structure
  (Table 22-10; 22.2.4.5.1 IDLE .. 22.2.4.5.8 DATA), 22.3.4 MDIO timing
  relationship to MDC (Figures 22-17, 22-18).

The chip is the STA (station management entity): it drives MDC and the
MDIO frames. peers() puts 32 PHYs (one at every PHYAD) on MDIO; they answer
read frames as 22.2.4.5.7/.8 and 22.3.4 require.

Clock: one sample per chip clock, 50 MHz (a 64-bit frame at 2.5 MHz MDC is
1280 clocks; far below the 40,000,000-clock threshold).

Trace bits: 0-7 are the uio wires (bidirectional, pulled up when nothing
drives them), 8-14 are uo_out[0..6] (outputs only), 16-23 are ui_in as
device models drive them. CHANNELS maps the decoder's channel ids to these.
"""

DECODER = "mdio"
MDIO_BIT, MDC_BIT = 0, 8
CHANNELS = {"mdc": MDC_BIT, "mdio": MDIO_BIT}
OPTIONS = {"show_debug_bits": "no"}
STACK = ()
ANNOTATION = "decode"
SAMPLERATE = 50e6
# Correct runs: <= 16 frames of 64 MDC cycles. At 1 MHz MDC (slower than the
# 2.5 MHz setting) that is 16 * 3200 = 51,200 clocks; host traffic (setup +
# <= 8 words per message over SPI) is well under 200,000 clocks. 1,000,000
# clocks (20 ms) leaves more than 2x margin.
MAX_CLOCKS = 1_000_000
# The decoder emits a frame's text on the frame's last rising MDC edge, and
# the PHY releases MDIO 200 ns after it; 2,000 clocks (40 us) is ample.
TAIL_CLOCKS = 2_000

N_MESSAGES = 14

CLK_NS = 1e9 / SAMPLERATE                  # 20 ns per sample
# 22.2.2.13 / 22.3.4: MDC high >= 160 ns, low >= 160 ns, period >= 400 ns.
MDC_MIN_HIGH_NS, MDC_MIN_LOW_NS, MDC_MIN_PERIOD_NS = 160, 160, 400
# 22.3.4 (Figure 22-17): MDIO sourced by the STA: setup >= 10 ns, hold >= 10 ns
# around the rising edge of MDC.
MDIO_SETUP_NS, MDIO_HOLD_NS = 10, 10
# 22.3.4 (Figure 22-18): MDIO sourced by the PHY is valid 0..300 ns after the
# rising edge of MDC. Our PHY model drives 200 ns (10 clocks) after it.
PHY_DELAY = 10
PREAMBLE = 32                              # 22.2.4.5.2


# ----------------------------------------------------------------- messages

def _w(phy, reg, data):
    return {"op": "write", "phy": phy, "reg": reg, "data": data}


def _r(phy, reg):
    return {"op": "read", "phy": phy, "reg": reg}


def messages(rng):
    """A list of Clause 22 management transactions:
    {"op": "write", "phy": 0..31, "reg": 0..31, "data": 0..65535} or
    {"op": "read", "phy": 0..31, "reg": 0..31}."""
    a = lambda: rng.randrange(32)            # noqa: E731
    groups = [
        [_w(31, 31, 0x0000), _r(31, 31)],                   # all-ones addresses, zero data
        [_w(0, 0, 0xFFFF), _r(0, 0)],                       # zero addresses, all-ones data
        [_w(a(), a(), rng.choice([0xAAAA, 0x5555])), ],     # alternating bits
        [_w(rng.choice([1, 16]), rng.choice([16, 1]), rng.choice([0x8001, 0x7FFE]))],
        [_r(0, 31), _r(31, 0)],                             # back-to-back reads
        [_r(a(), a())],                                     # a register never written
    ]
    p, q = a(), a()
    groups.append([_w(p, q, rng.randrange(0x10000)), _w(a(), a(), rng.randrange(0x10000)),
                   _r(p, q)])                               # back-to-back writes, read back
    rng.shuffle(groups)
    msgs = [m for g in groups for m in g]
    while len(msgs) < N_MESSAGES:
        msgs.insert(rng.randrange(len(msgs) + 1),
                    _w(a(), a(), rng.randrange(0x10000)) if rng.random() < 0.5 else _r(a(), a()))
    return msgs


def payload_bits(msg):
    """1 bit read/write + 5 bits PHYAD + 5 bits REGAD (+ 16 data bits for a write)."""
    return 11 + (16 if msg["op"] == "write" else 0)


# ----------------------------------------------------------------- the PHYs

def phy_reset_value(phy, reg):
    """What register reg of the PHY at address phy holds before any write."""
    return ((phy * 0x0841) ^ (reg * 0x2111) ^ 0x1D0F ^ ((phy + reg) << 13)) & 0xFFFF


class PhyBus:
    """32 Clause 22 PHYs, one at every PHYAD 0..31, sharing MDIO (uio pin 0).

    Each samples MDIO on the rising edge of MDC (22.3.4), recognises a
    frame after >= 32 preamble ones and ST = 01 (22.2.4.5.2/.3), stores the
    data of a write frame (OP = 01) and answers a read frame (OP = 10): it
    stays high-impedance for the first TA bit, drives 0 for the second and
    then the 16 register bits, bit 15 first (22.2.4.5.7/.8), each PHY_DELAY
    clocks (200 ns, within 22.3.4's 0..300 ns) after the rising edge of MDC,
    and releases MDIO PHY_DELAY clocks after the last data bit's edge.
    Registers are plain 16-bit storage (no self-clearing or read-only bits).
    step(wires) returns the uio pins it pulls low (bit 0 = MDIO)."""

    def __init__(self):
        self.regs = {}
        self.prev_mdc = None
        self.ones = 0
        self.bits = None                   # None: hunting for the preamble
        self.low = False
        self.sched = []                    # [clocks left, pull low?]
        self.read_value = 0

    def _later(self, low):
        self.sched.append([PHY_DELAY, low])

    def _edge(self, b):
        if self.bits is None:
            if b:
                self.ones += 1
            elif self.ones >= PREAMBLE:
                self.bits = [0]
            else:
                self.ones = 0
            return
        bits = self.bits
        bits.append(b)
        n = len(bits)
        if n == 2 and b != 1:              # not ST = 01 (Clause 45 or noise)
            self.bits, self.ones = None, 0
            return
        op = (bits[2] << 1 | bits[3]) if n >= 4 else None
        if n == 14 and op == 0b10:
            phy = int("".join(map(str, bits[4:9])), 2)
            reg = int("".join(map(str, bits[9:14])), 2)
            self.read_value = self.regs.get((phy, reg), phy_reset_value(phy, reg))
        if op == 0b10:
            if n == 15:                    # TA bit 1 sampled: drive TA bit 2 = 0
                self._later(True)
            elif 16 <= n <= 31:            # data bit 15 .. 0
                self._later(not (self.read_value >> (31 - n)) & 1)
        if n == 32:
            if op == 0b10:
                self._later(False)         # release after the last data bit
            elif op == 0b01:
                phy = int("".join(map(str, bits[4:9])), 2)
                reg = int("".join(map(str, bits[9:14])), 2)
                self.regs[(phy, reg)] = int("".join(map(str, bits[16:32])), 2)
            self.bits, self.ones = None, 0

    def step(self, wires):
        for s in self.sched:
            s[0] -= 1
        while self.sched and self.sched[0][0] <= 0:
            self.low = self.sched.pop(0)[1]
        mdc = (wires >> MDC_BIT) & 1
        if self.prev_mdc == 0 and mdc == 1:
            self._edge((wires >> MDIO_BIT) & 1)
        self.prev_mdc = mdc
        return (1 << MDIO_BIT) if self.low else 0


def peers(bench):
    """The PHYs on MDIO (uio pin 0)."""
    bench.gpio(PhyBus())


# ----------------------------------------------------------------- expected

def _read_values(msgs):
    regs, out = {}, []
    for m in msgs:
        key = (m["phy"], m["reg"])
        if m["op"] == "write":
            regs[key] = m["data"]
            out.append(m["data"])
        else:
            out.append(regs.get(key, phy_reset_value(*key)))
    return out


def expected(msgs):
    """One text per transaction: operation, the data on the wire (written by
    the STA, or returned by the PHY), PHY address and register address."""
    out = []
    for m, v in zip(msgs, _read_values(msgs)):
        if m["op"] == "write":
            out.append("WRITE: %04X PHYAD: %02d REGAD: %02d" % (v, m["phy"], m["reg"]))
        else:
            out.append("READ:  %04X PHYAD: %02d REGAD: %02d" % (v, m["phy"], m["reg"]))
    return out


# ----------------------------------------------------------------- limits

def limits(samples, msgs):
    """Spec limits the decoder does not check."""
    probs = []
    n = len(samples)
    if n < 2:
        return ["trace too short"]
    mdc = [(s >> MDC_BIT) & 1 for s in samples]
    mdio = [(s >> MDIO_BIT) & 1 for s in samples]
    rises = [i for i in range(1, n) if mdc[i] and not mdc[i - 1]]
    falls = [i for i in range(1, n) if mdc[i - 1] and not mdc[i]]

    def ns(c):
        return c * CLK_NS

    # 22.2.2.13 / 22.3.4: MDC high time >= 160 ns (every complete high pulse).
    fi = 0
    for r in rises:
        while fi < len(falls) and falls[fi] <= r:
            fi += 1
        if fi < len(falls) and ns(falls[fi] - r) < MDC_MIN_HIGH_NS:
            probs.append(f"MDC high {ns(falls[fi] - r):.0f} ns at clock {r} "
                         f"(min {MDC_MIN_HIGH_NS} ns, IEEE 802.3 22.2.2.13/22.3.4)")
            break
    # 22.2.2.13 / 22.3.4: MDC low time >= 160 ns (every low between two highs).
    ri = 0
    for f in falls:
        while ri < len(rises) and rises[ri] <= f:
            ri += 1
        if ri < len(rises) and ns(rises[ri] - f) < MDC_MIN_LOW_NS:
            probs.append(f"MDC low {ns(rises[ri] - f):.0f} ns at clock {f} "
                         f"(min {MDC_MIN_LOW_NS} ns, IEEE 802.3 22.2.2.13/22.3.4)")
            break
    # 22.2.2.13 / 22.3.4: MDC period >= 400 ns (rising edge to rising edge).
    for a, b in zip(rises, rises[1:]):
        if ns(b - a) < MDC_MIN_PERIOD_NS:
            probs.append(f"MDC period {ns(b - a):.0f} ns at clock {a} "
                         f"(min {MDC_MIN_PERIOD_NS} ns, IEEE 802.3 22.2.2.13/22.3.4)")
            break
    # 22.3.4 (Figure 22-17): MDIO setup >= 10 ns and hold >= 10 ns around the
    # rising MDC edge. At one sample per 20 ns, an MDIO change on the very
    # clock MDC rises is 0 ns from the edge (violation); one clock earlier or
    # later is 20 ns (meets both).
    for r in rises:
        if mdio[r] != mdio[r - 1]:
            probs.append(f"MDIO changes on the rising MDC edge at clock {r} "
                         f"(setup/hold >= 10 ns, IEEE 802.3 22.3.4)")
            break
    # 22.2.4.5.7: in a read frame the STA and the PHY both leave MDIO
    # high-impedance during the first TA bit, so the pulled-up line is 1 there.
    ones, k = 0, 0
    while k < len(rises):
        b = mdio[rises[k]]
        if b:
            ones += 1
            k += 1
            continue
        if ones >= PREAMBLE and k + 31 < len(rises):
            fb = [mdio[rises[k + j]] for j in range(32)]
            if fb[0:4] == [0, 1, 1, 0] and fb[14] != 1:
                probs.append(f"MDIO not released (reads 0) in the first TA bit of the read "
                             f"frame at clock {rises[k]} (IEEE 802.3 22.2.4.5.7)")
                break
            k += 32
        else:
            k += 1
        ones = 0
    return probs


# ----------------------------------------------------------------- synth

def _frame_bits(m, pre=PREAMBLE, lsb_first=False):
    """(level, who) per MDC cycle: level 1/0 driven by the STA, or None for
    released (high-impedance) cycles of a read frame."""
    def field(v, w):
        bits = [(v >> (w - 1 - i)) & 1 for i in range(w)]
        return bits[::-1] if lsb_first else bits
    out = [1] * pre + [0, 1]
    if m["op"] == "write":
        out += [0, 1] + field(m["phy"], 5) + field(m["reg"], 5) + [1, 0] + field(m["data"], 16)
    else:
        out += [1, 0] + field(m["phy"], 5) + field(m["reg"], 5) + [None] * 18
    return out


def _build(msgs, low=10, high=10, pre=PREAMBLE, lsb_first=False, on_edge=False,
           drive_ta_read=False, lead=200, gap=60):
    """STA waveform for msgs (MDC on bit 8, MDIO on bit 0) with the PHYs on
    the bus. Each MDC cycle: MDC low for `low` clocks with the new MDIO level
    put on at the falling edge, then high for `high` clocks; the rising edge
    is in the middle of the bit, `low` clocks after the change (setup) and
    `high` clocks before the next change (hold). Between frames MDC idles low
    and MDIO is released (IDLE, 22.2.4.5.1)."""
    sta = []                                  # (mdc, level or None)
    sta += [(0, None)] * lead
    for m in msgs:
        bits = _frame_bits(m, pre, lsb_first)
        if drive_ta_read and m["op"] == "read":
            bits[pre + 14] = 0                # STA keeps driving the first TA bit
        prev = None
        for b in bits:
            if on_edge:                       # data changes with the rising edge
                sta += [(0, prev)] * low + [(1, b)] * high
            else:
                sta += [(0, b)] * low + [(1, b)] * high
            prev = b
        sta += [(0, None)] * gap
    phy = PhyBus()
    out, pull = [], 0
    for mdc, lev in sta:
        level = 1 if lev is None else lev
        if pull & (1 << MDIO_BIT):
            level = 0
        w = (mdc << MDC_BIT) | (level << MDIO_BIT)
        out.append(w)
        pull = phy.step(w)                    # applies from the next clock
    return out


def synth(msgs):
    """A known-good waveform: MDC at 2.5 MHz (400 ns, 200 ns high/low)."""
    return _build(msgs)


# ----------------------------------------------------------------- broken

def _mdc_5mhz(msgs):
    """MDC at 5 MHz (100 ns high, 100 ns low): over the 2.5 MHz maximum."""
    return _build(msgs, low=5, high=5)


def _preamble_31(msgs):
    """An off-by-one preamble: 31 ones instead of 32."""
    return _build(msgs, pre=31)


def _lsb_first(msgs):
    """Addresses and data sent least significant bit first."""
    return _build(msgs, lsb_first=True)


def _data_on_clock_edge(msgs):
    """MDIO changes on the same clock as the rising MDC edge (no setup time)."""
    return _build(msgs, on_edge=True)


def _ta_driven_on_read(msgs):
    """The STA keeps driving MDIO (low) in the first turnaround bit of a read."""
    return _build(msgs, drive_ta_read=True)


BROKEN = {
    "mdc_5mhz": _mdc_5mhz,
    "preamble_31": _preamble_31,
    "lsb_first": _lsb_first,
    "data_on_clock_edge": _data_on_clock_edge,
    "ta_driven_on_read": _ta_driven_on_read,
}
