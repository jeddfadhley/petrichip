"""Round 5 hidden test for am230x (Aosong AM2302 / DHT22 single-bus sensor).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Roles. On the AM230x single bus the HOST (a microcontroller) pulls the line
low for Tbe to request a reading, releases it, and the SENSOR answers with
its 40-bit reading. The chip under test is the SENSOR: it is the only side
that carries the message (humidity and temperature). The host is a device
model here (peers()): it issues exactly N_MESSAGES start signals on a fixed
schedule, one per message.

Spec used (Aosong AM2302 datasheet "Digital-output relative humidity &
temperature sensor/module AM2302", sections "Single-bus communication" /
"single-bus data format" / table "single-bus signal characteristics";
the same table is in the Aosong AM2320 datasheet, section 7 "single bus
communication"):
    Tbe   host start low           0.8 / 1  / 20  ms   (min / typ / max)
    Tgo   host released -> resp.   20  / 30 / 200 us
    Trel  response low             75  / 80 / 85  us
    Treh  response high            75  / 80 / 85  us
    TLOW  bit low ("0" and "1")    48  / 50 / 55  us
    TH0   "0" high                 22  / 26 / 30  us
    TH1   "1" high                 68  / 70 / 75  us
    Ten   sensor end low           45  / 50 / 55  us
Data: 40 bits, MSB first: 16-bit RH (0.1 %RH), 16-bit T (0.1 degC, bit 15
= sign, 1 = negative, magnitude in bits 14..0), 8-bit check = low 8 bits
of the sum of the four data bytes.

Trace bits: 0 = SDA (uio[0], open drain, pulled up).
"""

SAMPLERATE = 50e6
US = 50                      # clocks per microsecond at 50 MHz

DECODER = "am230x"
CHANNELS = {"sda": 0}
OPTIONS = {"device": "am230x/rht"}   # AM2302/AM2320/RHT: 16-bit 0.1-unit fields
STACK = ()
ANNOTATION = "byte"          # every one of the 40 bits, checksum included

N_MESSAGES = 12

# The host model's schedule (decided here, see NOTES.md): start k pulls the
# line low from clock T0 + k*PERIOD for TBE clocks.
T0 = 10_000 * US             # 10 ms after the run starts
PERIOD = 10_000 * US         # one reading every 10 ms
TBE = 1_000 * US             # 1 ms: the datasheet's typical host start

# Sensor timing (spec min, max) in microseconds.
LIM = {
    "Tgo": (20, 200), "Trel": (75, 85), "Treh": (75, 85), "TLOW": (48, 55),
    "TH0": (22, 30), "TH1": (68, 75), "Ten": (45, 55),
}
# Typical values used by synth().
TYP = {"Tgo": 30, "Trel": 80, "Treh": 80, "TLOW": 50, "TH0": 26, "TH1": 70, "Ten": 50}

FRAME_MAX_US = 1000 + 200 + 85 + 85 + 40 * (55 + 75) + 55   # 6625 us, start included
LAST_END = T0 + (N_MESSAGES - 1) * PERIOD + FRAME_MAX_US * US
TAIL_CLOCKS = 10_000         # 200 us: the decoder closes a frame on the end rise
MAX_CLOCKS = 2 * (LAST_END + TAIL_CLOCKS) + 1_000_000      # >= 2x margin (~13.7 M)

# A start low must begin within this many clocks of its scheduled clock
# (the model and the recording may differ by a clock or so).
SLACK = 20 * US


def messages(rng):
    """12 readings {"rh": 0..65535, "t": -32767..32767}, raw field values in
    tenths (rh in 0.1 %RH, t in 0.1 degC). Sensor-range extremes, full-field
    extremes and random readings, shuffled."""
    msgs = [
        {"rh": 0, "t": 0},                # all-zero frame
        {"rh": 65535, "t": -32767},       # all-one fields, checksum wraps
        {"rh": 1000, "t": -400},          # 100.0 %RH, -40.0 degC (range ends)
        {"rh": 0, "t": 800},              # 0 %RH, +80.0 degC
        {"rh": 999, "t": -1},             # -0.1 degC: sign bit with tiny magnitude
        {"rh": rng.randrange(0, 65536), "t": rng.randrange(1, 32768)},
        {"rh": rng.randrange(0, 65536), "t": -rng.randrange(1, 32768)},
    ]
    for _ in range(N_MESSAGES - len(msgs)):
        msgs.append({"rh": rng.randrange(0, 1001), "t": rng.randrange(-400, 801)})
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """16 bits humidity + 16 bits temperature (the checksum is derived)."""
    return 32


def frame_bytes(msg):
    rh = msg["rh"]
    t = msg["t"]
    tw = (0x8000 | -t) if t < 0 else t
    b = [rh >> 8, rh & 0xFF, tw >> 8, tw & 0xFF]
    return b + [sum(b) & 0xFF]


def bits_of(bs, lsb_first=False):
    out = []
    for b in bs:
        r = range(8) if lsb_first else range(7, -1, -1)
        out += [(b >> i) & 1 for i in r]
    return out


def expected(msgs):
    return ["Byte: %#04x" % b for m in msgs for b in frame_bytes(m)]


# ---------------------------------------------------------------- limits

def _lows(samples):
    """[(fall, rise)] for every low run of SDA; rise = len if still low."""
    b = bytes(s & 1 for s in samples)
    n, i, out = len(b), 0, []
    while True:
        a = b.find(b"\x00", i)
        if a < 0:
            return out
        r = b.find(b"\x01", a)
        if r < 0:
            out.append((a, n))
            return out
        out.append((a, r))
        i = r


def limits(samples, msgs):
    p = []
    lows = _lows(samples)
    us = lambda c: c / US

    def chk(name, clocks, k, where):
        lo, hi = LIM[name]
        if not (lo * US <= clocks <= hi * US):
            p.append(f"frame {k}{where}: {name} {us(clocks):.2f} us, spec {lo}..{hi} us")

    i = 0
    for k, m in enumerate(msgs):
        sched = T0 + k * PERIOD
        # Nothing but the host's start may pull the line low between frames
        # (spec: the bus idles high; the sensor only drives in reply to a start).
        while i < len(lows) and lows[i][0] < sched - SLACK:
            p.append(f"line pulled low at clock {lows[i][0]} outside any reply")
            i += 1
        if i >= len(lows) or lows[i][0] > sched + SLACK:
            p.append(f"frame {k}: host start low not seen at clock {sched}")
            return p
        fr = lows[i:i + 43]
        if len(fr) < 43:
            p.append(f"frame {k}: {len(fr) - 1} sensor low pulses, need 42 (response, 40 bits, end)")
            return p
        st = fr[0]
        # The host releases after exactly TBE: a longer start low means the
        # sensor pulled the line while the host still held it (spec: the
        # sensor answers after the host releases, Tgo).
        if abs((st[1] - st[0]) - TBE) > US:
            p.append(f"frame {k}: start low {us(st[1] - st[0]):.1f} us, the host held it "
                     f"{us(TBE):.0f} us: the sensor drove the line during the start")
        chk("Tgo", fr[1][0] - st[1], k, "")                    # single-bus table: Tgo
        chk("Trel", fr[1][1] - fr[1][0], k, "")                # Trel
        chk("Treh", fr[2][0] - fr[1][1], k, "")                # Treh
        want = bits_of(frame_bytes(m))
        for j in range(40):
            lo = fr[2 + j]
            chk("TLOW", lo[1] - lo[0], k, f" bit {j}")         # TLOW
            hi = fr[3 + j][0] - lo[1]
            chk("TH1" if want[j] else "TH0", hi, k, f" bit {j}")   # TH0 / TH1
        chk("Ten", fr[42][1] - fr[42][0], k, "")               # Ten, then release
        if fr[42][1] >= len(samples):
            p.append(f"frame {k}: line still low at the end of the trace")
        i += 43
    for a, _ in lows[i:]:
        p.append(f"line pulled low at clock {a} after the last reply")
        break
    return p[:20]


# ---------------------------------------------------------------- synth

def _frame(msg, t=None, lsb_first=False, cs=None, end=True, scale=1.0):
    """Runs of (level, us) for one sensor reply after the host releases."""
    t = dict(TYP, **(t or {}))
    bs = frame_bytes(msg)
    if cs is not None:
        bs[4] = cs(bs[:4])
    runs = [(1, t["Tgo"]), (0, t["Trel"] * scale), (1, t["Treh"] * scale)]
    for bit in bits_of(bs, lsb_first):
        runs += [(0, t["TLOW"] * scale), (1, (t["TH1"] if bit else t["TH0"]) * scale)]
    if end:
        runs.append((0, t["Ten"] * scale))
    return runs


def _wave(msgs, **kw):
    out = []
    for k, m in enumerate(msgs):
        sched = T0 + k * PERIOD
        out += [1] * (sched - len(out))
        out += [0] * TBE
        for lvl, d in _frame(m, **kw):
            out += [lvl] * int(round(d * US))
    out += [1] * TAIL_CLOCKS
    return out


def synth(msgs):
    return _wave(msgs)


# ---------------------------------------------------------------- broken

def _lsb_first(msgs):
    """Bytes sent least significant bit first (the spec sends MSB first)."""
    return _wave(msgs, lsb_first=True)


def _xor_checksum(msgs):
    """Check byte computed as XOR of the data bytes instead of their sum."""
    def x(b):
        return b[0] ^ b[1] ^ b[2] ^ b[3]
    return _wave(msgs, cs=x)


def _slow_clock(msgs):
    """Every sensor time 10 % long (a wrong clock divider): TH1 77 us and
    Trel/Treh 88 us are out of spec, though the decoder still reads them."""
    return _wave(msgs, scale=1.1)


def _no_end_low(msgs):
    """The sensor releases the line right after the last bit's high time,
    without the Ten end low, so bit 40 is never closed."""
    return _wave(msgs, end=False)


def _early_response(msgs):
    """The response starts 12 us after the host releases (Tgo min 20 us)."""
    return _wave(msgs, t={"Tgo": 12})


BROKEN = {
    "lsb_first": _lsb_first,
    "xor_checksum": _xor_checksum,
    "slow_clock_10pct": _slow_clock,
    "no_end_low": _no_end_low,
    "early_response": _early_response,
}


# ---------------------------------------------------------------- peers

class _HostModel:
    """The microcontroller that reads the sensor: pulls SDA (uio[0]) low
    for TBE at T0 + k*PERIOD, k = 0..N_MESSAGES-1, and otherwise leaves the
    line to its pull-up. It never answers anything; it only listens."""

    def __init__(self):
        self.n = 0

    def step(self, wires):
        n = self.n
        self.n += 1
        if n >= T0 and (n - T0) // PERIOD < N_MESSAGES and (n - T0) % PERIOD < TBE:
            return 1          # pull pin 0 low
        return 0


def peers(bench):
    bench.gpio(_HostModel())
