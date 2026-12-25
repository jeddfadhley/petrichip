"""Round 5 hidden test for wiegand.

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and
the selftest (stranger/kit/selftest.py) use exactly these names.

Protocol: the Wiegand reader interface, SIA AC-01-1996.10 "Access Control
Standard Protocol for the 26-Bit Wiegand Reader Interface" (data format with
its two parity bits; pulse timing Tpw / Tpi), plus the widely published
34-bit variant (HID format H10306, HID "Understanding Card Data Formats"):
the same layout with a 16-bit facility code.

Clock: 50 MHz, one sample per clock (the shortest frame, 26 bits at 2 ms,
is about 2.6 M clocks, far below 40 M).

Trace bits: D0 on bit 8 (uo_out[0]), D1 on bit 9 (uo_out[1]); both lines
idle high, a bit is a low pulse on D0 (bit 0) or D1 (bit 1).
"""

DECODER = "wiegand"
CHANNELS = {"d0": 8, "d1": 9}
# Lines are active low (SIA AC-01: open-collector outputs pulled up by the
# panel, the reader pulls a line low for each bit). The decoder ends a frame
# when no new pulse starts within its bit window after the previous pulse
# start; the window must exceed the spec's longest pulse interval (Tpi max
# 20 ms), so the decoder never rejects a spec-legal interval: 32 ms.
OPTIONS = {"active": "low", "bitwidth_ms": 32}
STACK = ()
ANNOTATION = "state"     # one text per frame: bit count and every bit
SAMPLERATE = 50e6

CLK_US = 50              # clocks per microsecond at 50 MHz
D0_BIT, D1_BIT = 8, 9
IDLE = (1 << D0_BIT) | (1 << D1_BIT)

# Settings of this test (a common reader setting, inside the SIA ranges)
TPW_NOM = 50 * CLK_US          # pulse width 50 us
TPI_NOM = 2000 * CLK_US        # pulse interval 2 ms (leading edge to leading edge)
GAP_MIN = 50_000 * CLK_US      # idle between frames >= 50 ms (test setting, see NOTES)

# SIA AC-01-1996.10, timing table: Tpw 20..100 us, Tpi 200 us..20 ms
TPW_MIN, TPW_MAX = 20 * CLK_US, 100 * CLK_US
TPI_MIN, TPI_MAX = 200 * CLK_US, 20_000 * CLK_US

N_MESSAGES = 10
LEAD = 1000 * CLK_US           # idle before the first frame in synth()
SYNTH_GAP = 60_000 * CLK_US    # idle between frames in synth()

# Longest correct trace: 10 frames of 34 bits at 2 ms = 680 ms, 10 gaps of
# 50 ms = 500 ms, tail 50 ms: about 1.25 s = 62 M clocks. Margin 2.4x.
MAX_CLOCKS = 150_000_000
# The decoder closes a frame 32 ms after its last pulse started: 50 ms.
TAIL_CLOCKS = 2_500_000

FORMATS = {26: (8, 16), 34: (16, 16)}   # total bits: (facility bits, card bits)


def messages(rng):
    """10 messages {"format": 26 or 34, "facility": int, "card": int}."""
    extremes = [
        (26, 0, 0), (26, 255, 65535), (26, 0, 65535), (26, 255, 0),
        (26, 0xAA, 0x5555), (26, 1, 1), (26, 128, 32768),
        (34, 0, 0), (34, 65535, 65535), (34, 0x8000, 0x0001),
        (34, 0x5555, 0xAAAA), (34, 65535, 0), (34, 1, 0x8000),
    ]
    picks = rng.sample(extremes, 5)
    # make sure both formats appear among the extremes
    if len({p[0] for p in picks}) < 2:
        other = [e for e in extremes if e[0] != picks[0][0]]
        picks[-1] = rng.choice(other)
    while len(picks) < N_MESSAGES:
        fmt = rng.choice((26, 34))
        fb, cb = FORMATS[fmt]
        picks.append((fmt, rng.randrange(1 << fb), rng.randrange(1 << cb)))
    rng.shuffle(picks)
    return [{"format": f, "facility": fa, "card": c} for f, fa, c in picks]


def payload_bits(msg):
    fb, cb = FORMATS[msg["format"]]
    return fb + cb


def frame_bits(msg, lsb_first=False, parity_swap=False):
    """The bits on the wire, first to last: even parity over the first half
    of the data bits, facility MSB first, card MSB first, odd parity over the
    second half (SIA AC-01 26-bit format; H10306 for 34 bits)."""
    fb, cb = FORMATS[msg["format"]]

    def field(v, n):
        bits = [(v >> (n - 1 - i)) & 1 for i in range(n)]
        return bits[::-1] if lsb_first else bits
    data = field(msg["facility"], fb) + field(msg["card"], cb)
    half = len(data) // 2
    even = sum(data[:half]) & 1          # makes the first half + P even
    odd = 1 - (sum(data[half:]) & 1)     # makes the second half + P odd
    if parity_swap:
        even, odd = 1 - even, 1 - odd
    return [even] + data + [odd]


def expected(msgs):
    out = []
    for m in msgs:
        b = frame_bits(m)
        out.append("%d bits %s" % (len(b), "".join(map(str, b))))
    return out


def _pulses(samples):
    """(start, end, line) of every low pulse on D0 / D1, and problems."""
    pulses, probs = [], []
    start = {D0_BIT: None, D1_BIT: None}
    prev = IDLE
    first = samples[0] if samples else IDLE
    for b in (D0_BIT, D1_BIT):
        if not (first >> b) & 1:
            start[b] = 0
    prev = first
    both_low_seen = False
    for i, v in enumerate(samples):
        if v == prev:
            continue
        ch = v ^ prev
        for b in (D0_BIT, D1_BIT):
            if (ch >> b) & 1:
                if (v >> b) & 1:                 # rising: pulse ends
                    if start[b] is not None:
                        pulses.append((start[b], i, b))
                    start[b] = None
                else:
                    start[b] = i
        if not both_low_seen and not (v >> D0_BIT) & 1 and not (v >> D1_BIT) & 1:
            both_low_seen = True
            probs.append(f"D0 and D1 both low at clock {i} (one line pulses at a time)")
        prev = v
    for b in (D0_BIT, D1_BIT):
        if start[b] is not None:
            probs.append(f"{'D0' if b == D0_BIT else 'D1'} still low at end of trace")
    pulses.sort()
    return pulses, probs


def limits(samples, msgs):
    probs = []
    pulses, p = _pulses(samples)
    probs += p
    for s, e, b in pulses:
        w = e - s
        # SIA AC-01-1996.10, timing: pulse width Tpw 20 us min, 100 us max
        if not TPW_MIN <= w <= TPW_MAX:
            probs.append(f"pulse width {w / CLK_US:.2f} us at clock {s} "
                         f"(Tpw must be 20..100 us)")
            break
    for (s0, e0, _), (s1, e1, _) in zip(pulses, pulses[1:]):
        d = s1 - s0
        if d <= TPI_MAX:
            # SIA AC-01-1996.10, timing: pulse interval Tpi 200 us min (to 20 ms max)
            if d < TPI_MIN:
                probs.append(f"pulse interval {d / CLK_US:.2f} us at clock {s1} "
                             f"(Tpi must be 200 us..20 ms)")
                break
        else:
            # more than Tpi max (20 ms) since the last pulse: a new frame.
            # The spec has no frame delimiter; this test fixes the idle
            # between frames at >= 50 ms (TASK.md), longer than any Tpi.
            if s1 - e0 < GAP_MIN:
                probs.append(f"idle between frames {(s1 - e0) / CLK_US / 1000:.3f} ms "
                             f"at clock {s1} (need >= 50 ms; an interval over the "
                             f"20 ms Tpi maximum also lands here)")
                break
    return probs


def _wave(msgs, tpw=TPW_NOM, tpi=TPI_NOM, gap=SYNTH_GAP, **fb):
    out = [IDLE] * LEAD
    for k, m in enumerate(msgs):
        bits = frame_bits(m, **fb)
        for j, bit in enumerate(bits):
            low = IDLE & ~(1 << (D1_BIT if bit else D0_BIT))
            out += [low] * tpw
            if j < len(bits) - 1:
                out += [IDLE] * (tpi - tpw)
        out += [IDLE] * gap
    out += [IDLE] * TAIL_CLOCKS
    return out


def synth(msgs):
    return _wave(msgs)


def _lsb_first(msgs):
    """Facility and card shifted out LSB first (wrong bit order)."""
    return _wave(msgs, lsb_first=True)


def _parity_swapped(msgs):
    """Leading parity computed odd and trailing parity even (swapped sense)."""
    return _wave(msgs, parity_swap=True)


def _short_pulse(msgs):
    """Pulse width 10 us: below Tpw min 20 us (a tick count off by 5x)."""
    return _wave(msgs, tpw=10 * CLK_US)


def _fast_bits(msgs):
    """Pulse interval 150 us: below Tpi min 200 us."""
    return _wave(msgs, tpi=150 * CLK_US)


BROKEN = {
    "lsb_first": _lsb_first,
    "parity_swapped": _parity_swapped,
    "short_pulse": _short_pulse,
    "fast_bits": _fast_bits,
}
