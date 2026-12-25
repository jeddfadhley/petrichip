"""Round 5 hidden test for st7735 (Sitronix ST7735 TFT controller, 4-line serial).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec relied on: Sitronix ST7735 datasheet, V2.1 (the document the decoder
names, displayfuture.com/Display/datasheet/controller/ST7735.pdf):
  - "4-line serial interface" (section 9.4, serial interface / write mode):
    CSX low enables, D/CX low = command byte, high = parameter/data byte,
    SDA sampled on the rising edge of SCL, MSB (D7) first, 8 bits a byte.
  - "Serial interface characteristics" (section 10.4, AC characteristics):
    tSCYCW >= 66 ns, tSHW >= 15 ns, tSLW >= 15 ns, tSDS >= 10 ns,
    tSDH >= 10 ns, tCSS >= 15 ns, tCSH >= 15 ns, tCHW >= 40 ns,
    D/CX setup/hold >= 10 ns.
  - Command list and parameter counts (section 10.1 system function
    commands, 10.2 panel function commands).

Clock: one sample per chip clock (50 MHz, 20 ns a sample).

Trace bits: 8 = CSX (uo_out[0]), 9 = SCL (uo_out[1]), 10 = SDA (uo_out[2]),
11 = D/CX (uo_out[3]).
"""
import math

DECODER = "st7735"
CHANNELS = {"cs": 8, "clk": 9, "mosi": 10, "dc": 11}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "description"   # one text per command: its name, or code + parameters
SAMPLERATE = 50e6
MAX_CLOCKS = 2_000_000   # ~260 bytes worst case; see NOTES.md for the margin
TAIL_CLOCKS = 2_000      # the decoder needs no idle time; CS high settles here

N_MESSAGES = 12

CS, CLK, SDA, DC = 8, 9, 10, 11
NS = 1e9 / SAMPLERATE    # 20 ns per clock

# ---------------------------------------------------------------- messages
# Commands a write-only 4-line controller can send without having to wait
# afterwards (SWRESET / SLPIN / SLPOUT need ms-long waits, section 10.1;
# read commands need the display to drive SDA): code -> parameter count.
# Counts from the ST7735 V2.1 command tables (section 10.1 / 10.2).
KNOWN_PARAM = {0x2A: 4, 0x2B: 4, 0x30: 4, 0x36: 1, 0x3A: 1, 0xB1: 3, 0xB2: 3,
               0xB3: 6, 0xB4: 1, 0xB6: 2, 0xC0: 2, 0xC1: 1, 0xC2: 2, 0xC3: 2,
               0xC4: 2, 0xC5: 2, 0xFC: 2, 0xE0: 16, 0xE1: 16}
NO_PARAM = [0x00, 0x12, 0x13, 0x20, 0x21, 0x28, 0x29, 0x34, 0x38, 0x39]
OTHER_PARAM = {0x26: 1, 0x2D: 128, 0x35: 1, 0xC7: 1, 0xD1: 1, 0xD2: 1}
RAMWR = 0x2C
EXTREMES = [0x00, 0xFF, 0x80, 0x01, 0x7F, 0xFE, 0x55, 0xAA]


def _bytes(rng, n):
    out = [rng.choice(EXTREMES) if rng.random() < 0.3 else rng.randrange(256) for _ in range(n)]
    if n >= 4:                   # every long field holds both extremes
        out[rng.randrange(n)] = 0x00
        out[rng.randrange(n)] = 0xFF
    return out


def _msg(rng, cmd, n):
    return {"cmd": cmd, "data": _bytes(rng, n)}


def messages(rng):
    """One message = one command with its parameters:
    {"cmd": 0-255, "data": [0-255, ...]} (0 to 128 data bytes)."""
    msgs = [
        _msg(rng, 0x2D, 128),                                   # RGBSET: 128 parameters
        {"cmd": 0x26, "data": [rng.choice([0x01, 0x02, 0x04, 0x08, 0xFF])]},
        {"cmd": 0x35, "data": [rng.choice([0x00, 0x01, 0xFE, rng.randrange(256)])]},
        _msg(rng, rng.choice([0xC7, 0xD1, 0xD2]), 1),
        {"cmd": rng.choice([0x34, 0x38, 0x39]), "data": []},
        _msg(rng, 0x2A, 4),
        _msg(rng, 0x2B, 4),
        _msg(rng, RAMWR, 2 * rng.randint(1, 24)),             # 16-bit pixels
        _msg(rng, rng.choice([0xE0, 0xE1]), 16),
    ]
    pool = sorted(KNOWN_PARAM) + NO_PARAM + sorted(OTHER_PARAM)
    for _ in range(rng.randint(1, 4)):
        c = rng.choice(pool)
        n = KNOWN_PARAM.get(c, OTHER_PARAM.get(c, 0))
        msgs.append(_msg(rng, c, min(n, 16) if c != 0x2D else n))
    rng.shuffle(msgs)
    # The last command closes the one before it; it carries no parameters.
    msgs.append({"cmd": rng.choice(NO_PARAM), "data": []})
    return msgs


def payload_bits(msg):
    """8 bits for the command byte plus 8 per parameter byte."""
    return 8 * (1 + len(msg["data"]))


# ---------------------------------------------------------------- expected
_DESC = {
    0x00: "NOP: No operation",
    0x12: "PTLON: Partial mode on",
    0x13: "NORON: Partial off (normal)",
    0x20: "INVOFF: Display inversion off",
    0x21: "INVON: Display inversion on",
    0x28: "DISPOFF: Display off",
    0x29: "DISPON: Display on",
    0x2A: "CASET: Column address set",
    0x2B: "RASET: Row address set",
    0x2C: "RAMWR: Memory write",
    0x30: "PTLAR: Partial start/end address set",
    0x36: "MADCTL: Memory data address control",
    0x3A: "COLMOD: Interface pixel format",
    0xB1: "FRMCTR1: Frame rate control (in normal mode / full colors)",
    0xB2: "FRMCTR2: Frame rate control (in idle mode / 8-colors)",
    0xB3: "FRMCTR3: Frame rate control (in partial mode / full colors) ",
    0xB4: "INVCTR: Display inversion control",
    0xB6: "DISSET5: Display function set 5",
    0xC0: "PWCTR1: Power control 1",
    0xC1: "PWCTR2: Power control 2",
    0xC2: "PWCTR3: Power control 3",
    0xC3: "PWCTR4: Power control 4",
    0xC4: "PWCTR5: Power control 5",
    0xC5: "VMCTR1: VCOM control 1",
    0xFC: "PWCTR6: Power control 6",
    0xE0: "GMCTRP1: Gamma '+'polarity correction characteristics setting",
    0xE1: "GMCTRN1: Gamma '-'polarity correction characteristics setting",
}


def _text(m):
    if m["cmd"] in _DESC:
        return _DESC[m["cmd"]]
    data, dots = list(m["data"][:128]), ""
    if len(data) == 128:
        data, dots = data[:-1], "..."
    s = " ".join("%02X" % b for b in data) if data else "(none)"
    return "Unknown command: %02X. Data: %s%s" % (m["cmd"], s, dots)


def expected(msgs):
    """One text per command; a command's text appears when the next command
    byte arrives, so the last message (a parameterless command) closes the
    list and has no text of its own."""
    return [_text(m) for m in msgs[:-1]]


# ---------------------------------------------------------------- limits
def _clocks(ns):
    """The fewest whole clocks that last at least ns."""
    return math.ceil(ns / NS - 1e-9)


T_SCYCW = _clocks(66)    # 10.4 serial clock cycle (write) >= 66 ns  -> 4 clocks
T_SHW = _clocks(15)      # 10.4 SCL high pulse width (write) >= 15 ns
T_SLW = _clocks(15)      # 10.4 SCL low pulse width (write) >= 15 ns
T_SDS = _clocks(10)      # 10.4 data (SDA) setup to SCL rising >= 10 ns
T_SDH = _clocks(10)      # 10.4 data (SDA) hold after SCL rising >= 10 ns
T_DCS = _clocks(10)      # 10.4 D/CX setup >= 10 ns
T_DCH = _clocks(10)      # 10.4 D/CX hold >= 10 ns
T_CSS = _clocks(15)      # 10.4 CSX setup: CSX falling to first SCL rising >= 15 ns
T_CSH = _clocks(15)      # 10.4 CSX hold: last SCL rising to CSX rising >= 15 ns
T_CHW = _clocks(40)      # 10.4 CSX high pulse width >= 40 ns


def limits(samples, msgs):
    """Spec timing of the 4-line serial write (sections 9.4 and 10.4).
    Checked only while CSX is low (the display ignores SCL while CSX is
    high). Clock-granular: an edge at sample i happened between i-1 and i."""
    probs = []

    def bad(s):
        if len(probs) < 20:
            probs.append(s)

    n = len(samples)
    if n == 0:
        return ["empty trace"]
    b = lambda v, k: (v >> k) & 1
    prev = samples[0]
    cs_fall = None          # sample of the CSX falling edge that opened this window
    cs_rise = 0 if b(prev, CS) else None   # start of the current CSX high period
    last_rise = last_fall = None
    clk_edge = None         # last SCL edge in this window (pulse widths)
    bits = 0                # SCL rising edges in this window
    byte_open = False       # inside a byte: D/CX must hold
    byte_dc = None
    for i in range(1, n):
        v = samples[i]
        if v == prev:
            continue
        ch = v ^ prev
        cs_now = b(v, CS)
        # CSX edges
        if ch >> CS & 1:
            if cs_now == 0:               # falling: a transfer starts
                if cs_rise is not None and i - cs_rise < T_CHW:
                    bad(f"CSX high for {(i - cs_rise) * NS:.0f} ns at {i} (< 40 ns, tCHW)")
                cs_fall, last_rise, last_fall, clk_edge = i, None, None, None
                bits, byte_open = 0, False
            else:                         # rising: the transfer ends
                if last_rise is not None and i - last_rise < T_CSH:
                    bad(f"CSX rises {(i - last_rise) * NS:.0f} ns after SCL rising at {i} (tCSH)")
                if byte_open:
                    bad(f"CSX rises inside a byte at {i} ({bits % 8} bits sent)")
                cs_rise, cs_fall, byte_open = i, None, False
        if cs_now == 1:
            prev = v
            continue
        # D/CX must not change inside a byte (from its first SCL rising
        # edge until after the SCL falling edge that ends its 8th bit)
        if ch >> DC & 1 and byte_open:
            bad(f"D/CX changes inside a byte at {i}")
        if ch >> CLK & 1:
            if clk_edge is not None:
                w = i - clk_edge
                if b(v, CLK) == 0 and w < T_SHW:
                    bad(f"SCL high {w * NS:.0f} ns at {i} (tSHW)")
                if b(v, CLK) == 1 and w < T_SLW:
                    bad(f"SCL low {w * NS:.0f} ns at {i} (tSLW)")
            clk_edge = i
            if b(v, CLK) == 1:            # rising edge: SDA and D/CX sampled
                if cs_fall is None:
                    bad(f"SCL rises at {i} with no CSX falling edge before it")
                elif i - cs_fall < T_CSS:
                    bad(f"SCL rises {(i - cs_fall) * NS:.0f} ns after CSX falls at {i} (tCSS)")
                if last_rise is not None and i - last_rise < T_SCYCW:
                    bad(f"SCL period {(i - last_rise) * NS:.0f} ns at {i} (< 66 ns, tSCYCW)")
                for k in range(1, max(T_SDS, T_DCS) + 1):
                    p = samples[i - k]
                    if k <= T_SDS and b(p, SDA) != b(v, SDA):
                        bad(f"SDA changes {(k - 1) * NS:.0f} ns before SCL rising at {i} (tSDS)")
                    if k <= T_DCS and b(p, DC) != b(v, DC):
                        bad(f"D/CX changes {(k - 1) * NS:.0f} ns before SCL rising at {i} (tDCS)")
                for k in range(1, max(T_SDH, T_DCH)):
                    if i + k < n:
                        p = samples[i + k]
                        if k < T_SDH and b(p, SDA) != b(v, SDA):
                            bad(f"SDA changes {k * NS:.0f} ns after SCL rising at {i} (tSDH)")
                        if k < T_DCH and b(p, DC) != b(v, DC):
                            bad(f"D/CX changes {k * NS:.0f} ns after SCL rising at {i} (tDCH)")
                if bits % 8 == 0:
                    byte_open, byte_dc = True, b(v, DC)
                bits += 1
                last_rise = i
            else:                         # falling edge
                if last_fall is not None and i - last_fall < T_SCYCW:
                    bad(f"SCL period {(i - last_fall) * NS:.0f} ns at {i} (< 66 ns, tSCYCW)")
                last_fall = i
                if bits % 8 == 0 and bits and byte_open:
                    byte_open = False     # D/CX may change from the next clock on
        prev = v
    return probs


# ---------------------------------------------------------------- synth
def _wave(msgs, hi=2, lo=2, lsb=False, sda_at_rise=False, cs_gap=40, dc_at_fall=False):
    out = []
    st = {"cs": 0, "clk": 0, "sda": 0, "dc": 0}

    def emit(k=1):
        v = st["cs"] << CS | st["clk"] << CLK | st["sda"] << SDA | st["dc"] << DC
        out.extend([v] * k)

    emit(50)                     # power-up: every output low
    st["cs"] = 1
    emit(200)                    # idle: CSX high, SCL low
    for m in msgs:
        stream = [(m["cmd"], 0)] + [(d, 1) for d in m["data"]]
        st["dc"] = 0
        st["cs"] = 0             # CSX falls: transfer starts
        emit(2)
        for j, (byte, dc) in enumerate(stream):
            if not dc_at_fall:
                st["dc"] = dc
            order = range(8) if lsb else range(7, -1, -1)
            for bit in order:
                st["clk"] = 0
                if not sda_at_rise:
                    st["sda"] = byte >> bit & 1
                emit(lo)
                st["clk"] = 1
                if sda_at_rise:
                    st["sda"] = byte >> bit & 1
                emit(hi)
            st["clk"] = 0        # falling edge ending the 8th bit
            if dc_at_fall and j + 1 < len(stream):
                st["dc"] = stream[j + 1][1]
            emit(2)
        st["cs"] = 1             # CSX rises: transfer ends
        emit(cs_gap)
    emit(TAIL_CLOCKS)
    return out


def synth(msgs):
    """Known-good: SCL 12.5 MHz (2 clocks high, 2 low), SDA changes with
    the SCL falling edge, D/CX set before the byte, one CSX-low window per
    command, CSX high 800 ns between commands."""
    return _wave(msgs)


def _lsb_first(msgs):
    """Bytes shifted out LSB first."""
    return _wave(msgs, lsb=True)


def _scl_60ns(msgs):
    """SCL period 60 ns (16.7 MHz): above the 15.15 MHz write maximum."""
    return _wave(msgs, hi=1, lo=2)


def _sda_at_rise(msgs):
    """SDA changes on the same clock as SCL rises: no data setup time."""
    return _wave(msgs, sda_at_rise=True)


def _cs_gap_20ns(msgs):
    """CSX high for only one clock (20 ns) between commands."""
    return _wave(msgs, cs_gap=1)


def _dc_at_fall(msgs):
    """D/CX switched for the next byte on the same clock as the SCL falling
    edge that ends the current byte (D/CX not held through the byte)."""
    return _wave(msgs, dc_at_fall=True)


BROKEN = {
    "lsb_first": _lsb_first,
    "scl_60ns": _scl_60ns,
    "sda_no_setup": _sda_at_rise,
    "cs_high_20ns": _cs_gap_20ns,
    "dc_changes_at_last_fall": _dc_at_fall,
}
