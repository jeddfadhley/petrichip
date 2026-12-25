"""f08a: OTQ-4 (Odd-Toggle Quad). The inventor's reference: messages, encoder,
broken encoders, strict decoder.

Four wires, all idle 0. Each symbol is an *event*: a set of wires that toggle
together. The set always has an odd number of wires (1 or 3), so the XOR of
the four wires flips once per symbol and acts as the strobe. Wires A0..A2
toggle for the bits of a 3-bit digit; P toggles when the digit has an even
number of 1 bits. Messages are gap-framed; each ends with a closing event
that returns all wires to 0.
"""
import random   # noqa: F401

NAME = "OTQ-4 (Odd-Toggle Quad)"
WIRES = ["A0", "A1", "A2", "P"]
IDLE = [0, 0, 0, 0]
RATE_TOL = 0.05
CORNERS = ["nominal", "fast", "slow"]

T_SYM = 50            # nominal samples between events
WIN = 12              # event grouping window (samples after the first edge)
INT_MIN, INT_MAX = 42, 58
GAP_MIN = 250
MOD = 509
MAX_WORDS = 10


# ------------------------------------------------------------ messages
def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [4095], [4095] * MAX_WORDS, [0] * MAX_WORDS]
    while len(out) < n:
        k = rng.randint(1, MAX_WORDS)
        out.append([rng.randint(0, 4095) for _ in range(k)])
    rng.shuffle(out)
    return out[:n]


def payload_bits(msg):
    return 12 * len(msg)


# ------------------------------------------------------------ symbols
def check_value(digits, plus=1):
    c = 0
    for v in digits:
        c = (c * 11 + v + plus) % MOD
    return c


def msg_digits(words, plus=1):
    d = []
    for w in words:
        d += [(w >> 9) & 7, (w >> 6) & 7, (w >> 3) & 7, w & 7]
    c = check_value(d, plus)
    return d + [c >> 6, (c >> 3) & 7, c & 7]


def digit_mask(v):
    par = bin(v).count("1") & 1
    return v | ((0 if par else 1) << 3)


def msg_masks(words, plus=1):
    masks = [digit_mask(v) for v in msg_digits(words, plus)]
    st = 0
    for m in masks:
        st ^= m
    masks.append(st)          # closing event: back to all zeros
    return masks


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
    """toggles: list of (pos, wiremask). Returns samples of length end."""
    toggles.sort()
    out = []
    st, pos = 0, 0
    for p, m in toggles:
        if p > pos:
            out.extend([st] * (p - pos))
            pos = p
        st ^= m
    out.extend([st] * (end - pos))
    return out


def _encode(msgs, rng, corner=None, plus=1, period=T_SYM, skew=None,
            close_delay=None):
    k, jit = _timing(rng, corner)
    lead = 1200
    t = 0.0
    toggles = []
    for mi, words in enumerate(msgs):
        masks = msg_masks(words, plus)
        for i, m in enumerate(masks):
            tt = t + i * period
            if close_delay is not None and i == len(masks) - 1:
                tt = t + (i - 1) * period + close_delay
            base = lead + int(round(tt * k))
            for w in range(4):
                if m >> w & 1:
                    p = base + jit()
                    if skew and w == skew[0]:
                        p += skew[1]
                    toggles.append((p, 1 << w))
        t = tt
        gap = 400 if corner == "nominal" else (300 if corner == "fast" else
                                                (700 if corner == "slow" else rng.randint(300, 800)))
        t += gap
    end = lead + int(round(t * k)) + 1200
    return _render(toggles, end)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


def _broken_check(msgs, rng):
    """Check computed without the +1 per digit."""
    return _encode(msgs, rng, None, plus=0)


def _broken_skew(msgs, rng):
    """The P driver is slow: its edges lag the others by 16 samples (320 ns)."""
    return _encode(msgs, rng, None, skew=(3, 16))


def _broken_fast(msgs, rng):
    """Symbol period 38 samples instead of 50."""
    return _encode(msgs, rng, None, period=38)


def _broken_late_close(msgs, rng):
    """The closing event is sent 120 samples after the last check digit."""
    return _encode(msgs, rng, None, close_delay=120)


BROKEN = {"check_no_plus1": _broken_check, "slow_parity_wire": _broken_skew,
          "period_too_short": _broken_fast, "late_closing": _broken_late_close}


# ------------------------------------------------------------ decoder
def decode(samples):
    probs = []
    msgs = []
    N = len(samples)
    if N == 0:
        return [], []
    if samples[0] & 15:
        probs.append("capture does not begin with all wires 0")
    # edges: (index, wires that changed)
    edges = []
    prev = samples[0] & 15
    for i in range(1, N):
        s = samples[i] & 15
        if s != prev:
            edges.append((i, s ^ prev))
            prev = s
    # events
    events = []          # (t, mask, level after)
    j = 0
    while j < len(edges):
        t = edges[j][0]
        mask, seen, dbl = 0, 0, False
        while j < len(edges) and edges[j][0] <= t + WIN:
            m = edges[j][1]
            if seen & m:
                dbl = True
            seen |= m
            mask ^= m
            last = edges[j][0]
            j += 1
        if dbl:
            probs.append(f"event at {t}: a wire changes twice within {WIN} samples")
        events.append((t, mask, samples[last] & 15))
    # messages
    groups = []
    cur = []
    for i, ev in enumerate(events):
        if cur:
            d = ev[0] - cur[-1][0]
            if INT_MIN <= d <= INT_MAX:
                cur.append(ev)
                continue
            if d < GAP_MIN:
                probs.append(f"event at {ev[0]}: interval {d} outside {INT_MIN}..{INT_MAX} and below gap {GAP_MIN}")
            groups.append(cur)
            cur = []
        cur.append(ev)
    if cur:
        groups.append(cur)
        if N - cur[-1][0] < GAP_MIN:
            probs.append("message cut off at the end of the capture")
    for g in groups:
        t0 = g[0][0]
        bad = [e[0] for e in g if bin(e[1]).count("1") % 2 == 0]
        if bad:
            probs.append(f"message at {t0}: event(s) with an even number of wires at {bad[:3]}")
        if g[-1][2] != 0:
            probs.append(f"message at {t0}: wires not all 0 after its last event")
        n = len(g)
        if n % 4 or n < 8 or n > 4 * MAX_WORDS + 4:
            probs.append(f"message at {t0}: {n} events (must be 8..44, a multiple of 4)")
            continue
        digits = [e[1] & 7 for e in g]
        data, chk = digits[:-4], digits[-4:-1]
        c = check_value(data)
        if c != chk[0] * 64 + chk[1] * 8 + chk[2]:
            probs.append(f"message at {t0}: check {chk} != {c}")
        words = [data[i] * 512 + data[i + 1] * 64 + data[i + 2] * 8 + data[i + 3]
                 for i in range(0, len(data), 4)]
        msgs.append(words)
    return msgs, probs
