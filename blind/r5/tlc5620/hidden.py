"""Round 5 hidden test for tlc5620 (TI TLC5620 quadruple 8-bit DAC, serial input).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and the
selftest (stranger/kit/selftest.py) use exactly these names.

Spec: Texas Instruments TLC5620C/TLC5620I datasheet, SLAS081 ("Quadruple
8-bit digital-to-analog converters"), https://www.ti.com/lit/ds/symlink/tlc5620.pdf
  - Principles of operation, "Data interface"; Table 1 (serial input
    decode: A1 A0 select DAC A..D) and Table 2 / output equation
    (Vo = REF * CODE/256 * (1 + RNG)).
  - Recommended operating conditions, timing requirements (VDD = 5 V):
    tsu(DATA-CLK), tv(DATA-CLK), tsu(CLK-LOAD), tsu(LOAD-CLK), tw(CLKH),
    tw(CLKL), tw(LOAD), CLK frequency.
  - Figure "LOAD-controlled update (LDAC = low)".

Clock: 50 MHz, one sample per chip clock (20 ns per sample).
Mode: LDAC held low, so each LOAD pulse updates the addressed DAC output.
"""
import bisect
import math

DECODER = "tlc5620"
CLK, DATA, LOAD, LDAC = 8, 9, 10, 11          # uo_out[0..3]
CHANNELS = {"clk": CLK, "data": DATA, "load": LOAD, "ldac": LDAC}
VREF = 3.3                                    # same on all four REF inputs
OPTIONS = {"vref_a": VREF, "vref_b": VREF, "vref_c": VREF, "vref_d": VREF}
STACK = ()
ANNOTATION = "voltage-update"                 # DAC name + output voltage, LDAC low
SAMPLERATE = 50e6
NS = 1e9 / SAMPLERATE                         # 20 ns per sample
MAX_CLOCKS = 2_000_000
TAIL_CLOCKS = 10_000

N_MESSAGES = 12

# Timing requirements (SLAS081, recommended operating conditions, VDD = 5 V), ns
T_SU_DATA_CLK = 50      # tsu(DATA-CLK): DATA valid before CLK falls
T_V_DATA_CLK = 50       # tv(DATA-CLK): DATA held valid after CLK falls
T_SU_CLK_LOAD = 50      # tsu(CLK-LOAD): last CLK fall to LOAD fall
T_SU_LOAD_CLK = 50      # tsu(LOAD-CLK): LOAD rise to next CLK fall
T_W_CLKH = 50           # tw(CLKH): CLK high pulse width
T_W_CLKL = 50           # tw(CLKL): CLK low pulse width
T_W_LOAD = 250          # tw(LOAD): LOAD low pulse width
F_CLK_MAX = 1e6         # CLK frequency at most 1 MHz -> period >= 1000 ns


def _clocks(ns):
    """Fewest whole samples that last at least ns."""
    return math.ceil(ns / NS - 1e-9)


def messages(rng):
    """One message = {"dac": 0..3 (A..D), "rng": 0|1, "value": 0..255}."""
    fixed = [
        {"dac": 0, "rng": 0, "value": 255},
        {"dac": 1, "rng": 1, "value": 255},
        {"dac": 2, "rng": 1, "value": 1},
        {"dac": 3, "rng": 0, "value": 128},
        {"dac": 3, "rng": 1, "value": 0x55},
        {"dac": 0, "rng": 1, "value": 0xAA},
        {"dac": 2, "rng": 0, "value": 0},
        {"dac": 1, "rng": 0, "value": 0x7F},
    ]
    rng.shuffle(fixed)
    msgs = fixed + [{"dac": rng.randrange(4), "rng": rng.randrange(2),
                     "value": rng.randrange(1, 256)} for _ in range(N_MESSAGES - len(fixed))]
    return msgs


def payload_bits(msg):
    """2 (DAC address) + 1 (RNG) + 8 (value) = 11."""
    return 11


def _volts(msg):
    # Vo = REF * CODE / 256 * (1 + RNG): SLAS081 Table 2 / output equation
    return "%.2fV" % (VREF * (msg["value"] / 256) * (1 + msg["rng"]))


def expected(msgs):
    return ["Setting DAC%s voltage to %s" % ("ABCD"[m["dac"]], _volts(m)) for m in msgs]


def _word(msg):
    """The 11-bit serial word, first bit first: A1 A0 RNG D7..D0 (SLAS081, Data interface)."""
    v = (msg["dac"] << 9) | (msg["rng"] << 8) | msg["value"]
    return [(v >> (10 - i)) & 1 for i in range(11)]


def _edges(samples, bit):
    """[(index, new level)] for every change of bit (index = first sample at the new level)."""
    out, prev = [], (samples[0] >> bit) & 1 if samples else 0
    for i in range(1, len(samples)):
        b = (samples[i] >> bit) & 1
        if b != prev:
            out.append((i, b))
            prev = b
    return out


def limits(samples, msgs):
    p = []
    if not samples:
        return ["empty trace"]
    clk = _edges(samples, CLK)
    dat = [i for i, _ in _edges(samples, DATA)]
    load = _edges(samples, LOAD)
    clk_f = [i for i, b in clk if b == 0]
    clk_r = [i for i, b in clk if b == 1]
    load_f = [i for i, b in load if b == 0]
    load_r = [i for i, b in load if b == 1]

    def add(s):
        if len(p) < 12:
            p.append(s)

    su, hv = _clocks(T_SU_DATA_CLK), _clocks(T_V_DATA_CLK)
    for f in clk_f:
        # tsu(DATA-CLK) >= 50 ns: no DATA change in the 50 ns before CLK falls
        k = bisect.bisect_right(dat, f) - 1
        if k >= 0 and f - dat[k] < su:
            add(f"tsu(DATA-CLK): DATA changed {(f - dat[k]) * NS:.0f} ns before CLK fall at {f} (min 50 ns)")
        # tv(DATA-CLK) >= 50 ns: no DATA change in the 50 ns after CLK falls
        k = bisect.bisect_right(dat, f)
        if k < len(dat) and dat[k] - f < hv:
            add(f"tv(DATA-CLK): DATA changed {(dat[k] - f) * NS:.0f} ns after CLK fall at {f} (min 50 ns)")
    # tw(CLKH), tw(CLKL) >= 50 ns: CLK pulse widths
    for (a, b), (c, _) in zip(clk, clk[1:]):
        w = c - a
        if b == 1 and w < _clocks(T_W_CLKH):
            add(f"tw(CLKH): CLK high {w * NS:.0f} ns at {a} (min 50 ns)")
        if b == 0 and w < _clocks(T_W_CLKL):
            add(f"tw(CLKL): CLK low {w * NS:.0f} ns at {a} (min 50 ns)")
    # CLK frequency <= 1 MHz: falling-to-falling and rising-to-rising >= 1000 ns
    per = _clocks(1e9 / F_CLK_MAX)
    for edges, what in ((clk_f, "fall"), (clk_r, "rise")):
        for a, b in zip(edges, edges[1:]):
            if b - a < per:
                add(f"f(CLK): CLK {what}-to-{what} {(b - a) * NS:.0f} ns at {a} (min 1000 ns, 1 MHz)")
    # tsu(CLK-LOAD) >= 50 ns: last CLK fall before LOAD falls
    for f in load_f:
        k = bisect.bisect_right(clk_f, f) - 1
        if k >= 0 and f - clk_f[k] < _clocks(T_SU_CLK_LOAD):
            add(f"tsu(CLK-LOAD): CLK fell {(f - clk_f[k]) * NS:.0f} ns before LOAD fall at {f} (min 50 ns)")
    # tsu(LOAD-CLK) >= 50 ns: LOAD rise before the next CLK fall
    for r in load_r:
        k = bisect.bisect_left(clk_f, r)
        if k < len(clk_f) and clk_f[k] - r < _clocks(T_SU_LOAD_CLK):
            add(f"tsu(LOAD-CLK): CLK fell {(clk_f[k] - r) * NS:.0f} ns after LOAD rise at {r} (min 50 ns)")
    # tw(LOAD) >= 250 ns: LOAD low pulse width; and (Data interface) data is
    # clocked in only while LOAD is high: no CLK fall during the LOAD pulse
    for f in load_f:
        k = bisect.bisect_right(load_r, f)
        r = load_r[k] if k < len(load_r) else len(samples)
        if r - f < _clocks(T_W_LOAD):
            add(f"tw(LOAD): LOAD low {(r - f) * NS:.0f} ns at {f} (min 250 ns)")
        k = bisect.bisect_left(clk_f, f)
        if k < len(clk_f) and clk_f[k] < r:
            add(f"CLK fell at {clk_f[k]} while LOAD was low (LOAD pulse at {f})")
    return p


# ---- known-good waveform -------------------------------------------------
# 1 MHz CLK (the spec's maximum), 50/50: CLK idles low, rises, falls mid-bit.
HALF = 25           # 500 ns high, 500 ns low
LEAD = 200          # idle at the start (4 us)
LOAD_W = 25         # LOAD low 500 ns
GAP = 100           # idle between words (2 us)


def _build(msgs, half=HALF, word=_word, load_w=LOAD_W, gap=GAP, clk_to_load=HALF,
           data_shift=0):
    out = []
    ldac = 0          # LDAC tied low

    def emit(n, clk, data, load):
        out.extend([(clk << CLK) | (data << DATA) | (load << LOAD) | (ldac << LDAC)] * n)

    d = 0
    emit(LEAD, 0, 0, 1)
    for m in msgs:
        bits = word(m)
        for b in bits:
            # DATA changes while CLK is low (mid low phase), CLK rises, then falls
            emit(half // 2, 0, d, 1)
            d = b
            emit(half - half // 2, 0, d, 1)
            emit(half, 1, d, 1)
        emit(clk_to_load, 0, d, 1)       # tsu(CLK-LOAD)
        emit(load_w, 0, d, 0)            # LOAD pulse: latch, output updates
        emit(gap, 0, d, 1)
    emit(TAIL_CLOCKS, 0, d, 1)
    if data_shift:
        # DATA moved earlier: each change lands data_shift samples sooner
        sh = [(s & ~(1 << DATA)) for s in out]
        for i in range(len(out)):
            j = min(len(out) - 1, i + data_shift)
            sh[i] |= out[j] & (1 << DATA)
        out = sh
    return out


def synth(msgs):
    return _build(msgs)


def _lsb_first(msgs):
    # value sent LSB first (bit order mistake): A1 A0 RNG D0..D7
    def w(m):
        b = _word(m)
        return b[:3] + b[3:][::-1]
    return _build(msgs, word=w)


def _fast_clock(msgs):
    # SPI-style 5 MHz clock: CLK period 200 ns, beyond the 1 MHz maximum
    return _build(msgs, half=5)


def _short_load(msgs):
    # LOAD strobe of one 100 ns pulse: below tw(LOAD) = 250 ns
    return _build(msgs, load_w=5)


def _data_on_falling_edge(msgs):
    # DATA updated one clock (20 ns) after CLK falls, as a shifter that moves
    # the next bit out on the falling edge does: tv(DATA-CLK) = 50 ns violated,
    # though the decoder still reads every bit right
    return _build(msgs, data_shift=HALF // 2 - 1)


def _ten_bits(msgs):
    # RNG bit left out: 10-bit word A1 A0 D7..D0
    def w(m):
        b = _word(m)
        return b[:2] + b[3:]
    return _build(msgs, word=w)


BROKEN = {
    "value_lsb_first": _lsb_first,
    "clock_5mhz": _fast_clock,
    "load_pulse_100ns": _short_load,
    "data_hold_20ns": _data_on_falling_edge,
    "rng_bit_missing": _ten_bits,
}
