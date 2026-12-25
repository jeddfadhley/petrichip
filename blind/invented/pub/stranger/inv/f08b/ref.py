"""f08b: SWL-4 (Strobe-Width Latch). The inventor's reference: messages,
encoder, broken encoders, strict decoder.

Wire STB carries one high pulse per nibble. Three data wires D0..D2 carry the
low three bits of the nibble as levels, latched at the rising edge of STB;
the WIDTH of the strobe pulse carries the fourth bit (short = 0, long = 1).
Data may change only while STB is low and away from its edges. Messages are
gap-framed byte strings, high nibble first, ending in a rotate-XOR check.
"""
import bisect
import random   # noqa: F401

NAME = "SWL-4 (Strobe-Width Latch)"
WIRES = ["STB", "D0", "D1", "D2"]
IDLE = [0, 0, 0, 0]
RATE_TOL = 0.05
CORNERS = ["nominal", "fast", "slow"]

T_SHORT, T_LONG, T_LOW, T_SET = 40, 80, 60, 30
SHORT = (33, 47)
LONG = (71, 89)
LOW = (52, 68)
GAP_MIN = 250
KEEP = 12          # no data edge within KEEP samples of a strobe pulse
MAX_BYTES = 16
SEED = 0xA5


# ------------------------------------------------------------ messages
def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255], [255] * MAX_BYTES, [0] * MAX_BYTES]
    while len(out) < n:
        k = rng.randint(1, MAX_BYTES)
        out.append([rng.randint(0, 255) for _ in range(k)])
    rng.shuffle(out)
    return out[:n]


def payload_bits(msg):
    return 8 * len(msg)


def check_byte(data, seed=SEED):
    c = seed
    for b in data:
        c = ((c << 1) | (c >> 7)) & 0xFF
        c ^= b
    return c


def msg_nibbles(data, seed=SEED, swap=False):
    out = []
    for b in list(data) + [check_byte(data, seed)]:
        hi, lo = b >> 4, b & 15
        out += [lo, hi] if swap else [hi, lo]
    return out


# ------------------------------------------------------------ encoder
def _timing(rng, corner):
    if corner == "nominal":
        return 1.0, (lambda: 0)
    if corner == "fast":
        return 1 - RATE_TOL, (lambda: rng.choice((-2, 2)))
    if corner == "slow":
        return 1 + RATE_TOL, (lambda: rng.choice((-2, 2)))
    k = rng.uniform(1 - RATE_TOL, 1 + RATE_TOL)
    return k, (lambda: rng.randint(-2, 2))


def _render(toggles, end):
    toggles.sort()
    out = []
    st, pos = 0, 0
    for p, w, lvl in toggles:
        if p > pos:
            out.extend([st] * (p - pos))
            pos = p
        st = (st & ~(1 << w)) | (lvl << w)
    out.extend([st] * (end - pos))
    return out


def _encode(msgs, rng, corner=None, seed=SEED, swap=False, setup=T_SET,
            long_w=T_LONG):
    k, jit = _timing(rng, corner)
    lead = 1200
    t = 0.0
    ev = []           # (pos, wire, level)

    def at(tt):
        return lead + int(round(tt * k)) + jit()

    data_lv = 0
    for data in msgs:
        nibs = msg_nibbles(data, seed, swap)
        rise = t + T_SET
        for i, nb in enumerate(nibs):
            d = nb & 7
            chg = rise - setup
            for w in range(3):
                b = d >> w & 1
                if b != (data_lv >> w & 1):
                    ev.append((at(chg), w + 1, b))
            data_lv = d
            width = long_w if nb & 8 else T_SHORT
            ev.append((at(rise), 0, 1))
            ev.append((at(rise + width), 0, 0))
            fall = rise + width
            rise = fall + T_LOW
        # data back to 0 after the message
        for w in range(3):
            if data_lv >> w & 1:
                ev.append((at(fall + T_SET), w + 1, 0))
        data_lv = 0
        gap = 400 if corner == "nominal" else (300 if corner == "fast" else
                                                (700 if corner == "slow" else rng.randint(300, 800)))
        t = fall + gap
    end = lead + int(round(t * k)) + 1200
    return _render(ev, end)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


def _broken_seed(msgs, rng):
    """Check byte started from 0 instead of 0xA5."""
    return _encode(msgs, rng, None, seed=0)


def _broken_setup(msgs, rng):
    """Data changes only 6 samples (120 ns) before the strobe rises."""
    return _encode(msgs, rng, None, setup=6)


def _broken_width(msgs, rng):
    """Long pulses 60 samples wide: neither short nor long."""
    return _encode(msgs, rng, None, long_w=60)


def _broken_order(msgs, rng):
    """Low nibble sent first."""
    return _encode(msgs, rng, None, swap=True)


BROKEN = {"check_seed_zero": _broken_seed, "setup_too_short": _broken_setup,
          "long_pulse_60": _broken_width, "low_nibble_first": _broken_order}


# ------------------------------------------------------------ decoder
def decode(samples):
    probs = []
    msgs = []
    N = len(samples)
    if N == 0:
        return [], []
    if samples[0] & 15:
        probs.append("capture does not begin with all wires 0")
    if samples[-1] & 15:
        probs.append("capture does not end with all wires 0")
    rises, falls, dedges = [], [], []
    prev = samples[0] & 15
    for i in range(1, N):
        s = samples[i] & 15
        if s != prev:
            x = s ^ prev
            if x & 1:
                (rises if s & 1 else falls).append(i)
            if x & 14:
                dedges.append(i)
            prev = s
    if samples[0] & 1:                 # STB high at the start: drop that fall
        falls = falls[1:]
    pulses = []                        # (rise, fall or None)
    for i, r in enumerate(rises):
        pulses.append((r, falls[i] if i < len(falls) else None))
    groups, cur = [], []
    for i, (r, f) in enumerate(pulses):
        if f is None:
            probs.append(f"pulse at {r}: cut off at the end of the capture")
            break
        w = f - r
        if SHORT[0] <= w <= SHORT[1]:
            hi = 0
        elif LONG[0] <= w <= LONG[1]:
            hi = 8
        else:
            probs.append(f"pulse at {r}: width {w} neither short nor long")
            hi = 0
        j = bisect.bisect_left(dedges, r - KEEP)
        if j < len(dedges) and dedges[j] <= f + KEEP:
            probs.append(f"pulse at {r}: data edge at {dedges[j]} within {KEEP} samples")
        cur.append(hi | (samples[r] >> 1 & 7))
        if i + 1 < len(pulses):
            low = pulses[i + 1][0] - f
            if LOW[0] <= low <= LOW[1]:
                continue
            if low < GAP_MIN:
                probs.append(f"pulse at {r}: low time {low} after it is neither {LOW[0]}..{LOW[1]} nor a gap")
        else:
            if N - f < GAP_MIN:
                probs.append(f"pulse at {r}: message cut off at the end of the capture")
        groups.append(cur)
        cur = []
    if cur:
        groups.append(cur)
    for g in groups:
        n = len(g)
        if n % 2 or n < 4 or n > 2 * MAX_BYTES + 2:
            probs.append(f"message of {n} nibbles (must be even, 4..{2 * MAX_BYTES + 2})")
            continue
        by = [g[i] * 16 + g[i + 1] for i in range(0, n, 2)]
        data, c = by[:-1], by[-1]
        if check_byte(data) != c:
            probs.append(f"message {data[:4]}...: check {c:#04x} != {check_byte(data):#04x}")
        msgs.append(data)
    return msgs, probs
