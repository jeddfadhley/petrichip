"""Round 5 hidden test for r5pwb (PWB, pulse-width bytes; spec/SPEC.md).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for the choices made here.

Clock: one sample per chip clock, 50 MHz (a longest frame is ~4.5 ms, far
below 40,000,000 clocks). DATA is trace bit 8 = uo_out[0] (push-pull, only
the chip drives it, SPEC section 1).
"""

DECODER = "r5pwb"
CHANNELS = {"data": 8}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "frame"     # one text per frame, carrying every data byte
SAMPLERATE = 50e6
# Longest correct frame: start 45+12 us, 128 bits x (22+12) us = ~4.41 ms,
# plus >= 150 us end-of-frame idle -> ~4.6 ms; 12 messages -> ~55 ms = 2.8M
# clocks. 10M clocks (200 ms) leaves > 3x for setup and host time.
MAX_CLOCKS = 10_000_000
TAIL_CLOCKS = 10_000     # 200 us: > the 150 us end of frame (section 4) and the 100 us receiver gap (section 5)

N_MESSAGES = 12

US = int(SAMPLERATE // 1_000_000)        # clocks per microsecond (50)
BIT = 1 << CHANNELS["data"]

# Transmitter limits, SPEC section 2 (inclusive, in clocks).
START = (35 * US, 45 * US)               # 40 us +- 5 us
ZERO = (8 * US, 12 * US)                 # 10 us +- 2 us
ONE = (18 * US, 22 * US)                 # 20 us +- 2 us
LOW = (8 * US, 12 * US)                  # 10 us +- 2 us between pulses of a frame
EOF_LOW = 150 * US                       # section 4: >= 150 us low after a frame


def messages(rng):
    """One message = a list of 1..16 ints, each 0..255 (the frame's data
    bytes in order, SPEC section 3)."""
    msgs = [
        [0x00],                                         # shortest frame, all zero bits
        [0xFF] * 16,                                    # longest frame, all one bits
        [0x80, 0x01],                                   # MSB-first vs LSB-first detector
        [0xAA, 0x55] * rng.randint(2, 5),               # alternating bits
        [rng.choice([0x00, 0xFF]) for _ in range(rng.randint(3, 15))],
        [rng.randrange(256)],                           # random single byte
        [rng.randrange(256) for _ in range(16)],        # random, maximum length
    ]
    while len(msgs) < N_MESSAGES:
        msgs.append([rng.randrange(256) for _ in range(rng.randint(1, 16))])
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """8 bits per data byte."""
    return 8 * len(msg)


def expected(msgs):
    return ["FRAME " + " ".join("%02X" % v for v in m) for m in msgs]


def _pulses(samples):
    """(rise, fall) clock indices of every high pulse on DATA, and whether the
    trace ends high."""
    out, rise, prev = [], None, 0
    for i, s in enumerate(samples):
        v = s & BIT
        if v and not prev:
            rise = i
        elif prev and not v:
            out.append((rise, i))
        prev = v
    return out, bool(prev)


def _kind(w):
    for name, (lo, hi) in (("start", START), ("0", ZERO), ("1", ONE)):
        if lo <= w <= hi:
            return name
    return None


def limits(samples, msgs):
    """Transmitter timing limits of SPEC sections 1, 2 and 4. The decoder only
    applies the receiver's wide windows (section 5); these are the narrower
    transmitter tolerances."""
    probs = []
    pulses, ends_high = _pulses(samples)
    if samples and samples[0] & BIT:
        probs.append("DATA not low (idle) at the start of the trace (section 1)")
    if ends_high:
        probs.append("DATA high at the end of the trace (section 1: idles low)")
    prev_fall = None
    for k, (r, f) in enumerate(pulses):
        w = f - r
        kind = _kind(w)
        if kind is None:
            # section 2: start 40+-5 us, bit 0 10+-2 us, bit 1 20+-2 us
            probs.append(f"pulse #{k} at clock {r}: high {w / US:.2f} us, not 40+-5, 10+-2 or 20+-2 us (section 2)")
        if prev_fall is not None:
            g = r - prev_fall
            if kind == "start":
                if g < EOF_LOW:
                    # section 4: >= 150 us low after the last bit before the next frame
                    probs.append(f"pulse #{k} at clock {r}: new frame after {g / US:.2f} us low, need >= 150 us (section 4)")
            elif not (LOW[0] <= g <= LOW[1]):
                # section 2: 10 +- 2 us low between pulses of one frame
                probs.append(f"pulse #{k} at clock {r}: low {g / US:.2f} us before it, not 10+-2 us (section 2)")
        prev_fall = f
        if len(probs) > 20:
            break
    if pulses and not ends_high and len(samples) - pulses[-1][1] < EOF_LOW:
        # section 4: the line stays low >= 150 us after the last bit
        probs.append(f"only {(len(samples) - pulses[-1][1]) / US:.2f} us low after the last frame, need >= 150 us (section 4)")
    return probs


def _wave(msgs, start=40, zero=10, one=20, low=10, eof=200, lead=100, msb_first=True):
    """Waveform from spec timings in microseconds (floats allowed)."""
    out = []

    def put(level, us):
        out.extend([BIT if level else 0] * int(round(us * US)))

    put(0, lead)
    for m in msgs:
        put(1, start)
        for b in m:
            order = range(7, -1, -1) if msb_first else range(8)
            for i in order:
                put(0, low)
                put(1, one if (b >> i) & 1 else zero)
        put(0, eof)
    return out


def synth(msgs):
    """Nominal timings (section 2), 200 us idle between frames (section 4)."""
    return _wave(msgs)


def _slow_clock(msgs):
    """Bit timer 25% slow (e.g. wrong clock divider): start 50 us, 0 = 12.5 us,
    1 = 25 us, lows 12.5 us. The receiver windows still decode it, but every
    width is outside section 2's tolerance."""
    return _wave(msgs, start=50, zero=12.5, one=25, low=12.5, eof=250)


def _lsb_first(msgs):
    """Bytes sent least significant bit first (section 3 says MSB first)."""
    return _wave(msgs, msb_first=False)


def _short_eof(msgs):
    """Only 110 us low between frames: enough for a receiver to end the
    frame (100 us), less than section 4's 150 us."""
    return _wave(msgs, eof=110)


def _long_low(msgs):
    """15 us low between pulses (section 2 allows 10 +- 2 us)."""
    return _wave(msgs, low=15)


def _no_start(msgs):
    """Start pulse forgotten after the first frame."""
    out = _wave(msgs[:1])
    rest = _wave(msgs[1:], start=0, lead=0)
    return out + rest


BROKEN = {
    "slow_clock": _slow_clock,
    "lsb_first": _lsb_first,
    "short_eof_gap": _short_eof,
    "long_low": _long_low,
    "no_start": _no_start,
}
