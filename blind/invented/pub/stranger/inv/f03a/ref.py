"""f03a: RUNTRIT. Every run (high and low) after a START pulse carries one
trit in its duration (3 widths); trit pairs carry 3-bit groups; CRC-8.
See SPEC.md. Samples: one int per 20 ns; bit 0 is DATA.
"""
import random   # noqa: F401

NAME = "RUNTRIT"
WIRES = ["DATA"]
IDLE = [0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow"]

# nominal durations, samples (20 ns)
TRIT = (50, 80, 110)          # 1.0, 1.6, 2.2 us
START = 200                   # 4.0 us, high
GAP_NOM, GAP_MIN, GAP_MAX_RANDOM = 1000, 500, 3000
EDGE_IDLE = 2000

# receiver windows (inclusive), samples
TRIT_WIN = ((42, 58), (70, 90), (98, 122))
START_WIN = (180, 220)
GAP_RX = 400                  # a low run >= this ends a frame

MAX_BYTES = 15


def crc8(data, init=0x00):
    c = init
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255] * MAX_BYTES]
    while len(out) < n:
        k = rng.choice((1, 2, 3, rng.randint(1, MAX_BYTES), MAX_BYTES))
        out.append([rng.choice((0, 255, rng.randrange(256))) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def _trits(data, crc_fn=crc8, swap=False):
    by = list(data) + [crc_fn(data)]
    bits = []
    for b in by:
        bits += [(b >> (7 - i)) & 1 for i in range(8)]
    while len(bits) % 3:
        bits.append(0)
    t = []
    for i in range(0, len(bits), 3):
        v = bits[i] * 4 + bits[i + 1] * 2 + bits[i + 2]
        a, b = v // 3, v % 3
        t += [b, a] if swap else [a, b]
    return t


def _runs_for(msgs, gap_fn, trits_fn=_trits, start=START, trit=TRIT):
    """[(level, nominal_len)] for the whole capture (idle excluded at ends)."""
    rs = []
    for i, m in enumerate(msgs):
        rs.append((1, start))
        lvl = 0
        for t in trits_fn(m):
            rs.append((lvl, trit[t]))
            lvl ^= 1
        if i < len(msgs) - 1:
            rs.append((0, gap_fn()))
    return rs


def _render(rs, rate, jit):
    """rs: runs between the leading and trailing idle. Edge k gets jitter jit(k)."""
    edges = []
    t = 0
    for k, (lvl, n) in enumerate(rs):
        edges.append(EDGE_IDLE + int(round(t * rate)) + jit(k))
        t += n
    edges.append(EDGE_IDLE + int(round(t * rate)) + jit(len(rs)))
    out = [0] * edges[0]
    for k, (lvl, n) in enumerate(rs):
        out.extend([lvl] * (edges[k + 1] - edges[k]))
    out.extend([0] * EDGE_IDLE)
    return out


def _timing(rng, corner):
    if corner == "nominal":
        return 1.0, (lambda k: 0), (lambda: GAP_NOM)
    if corner == "fast":
        return 1 - RATE_TOL, (lambda k: 2 if k % 2 == 0 else -2), (lambda: GAP_MIN)
    if corner == "slow":
        return 1 + RATE_TOL, (lambda k: 2 if k % 2 == 0 else -2), (lambda: GAP_MAX_RANDOM)
    rate = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    js = {}

    def jit(k):
        if k not in js:
            js[k] = rng.randint(-2, 2)
        return js[k]
    return rate, jit, (lambda: rng.randint(GAP_MIN, GAP_MAX_RANDOM))


def encode(msgs, rng, corner=None):
    rate, jit, gap = _timing(rng, corner)
    return _render(_runs_for(msgs, gap), rate, jit)


# ------------------------------------------------------------ broken senders

def _broken_crc_init(msgs, rng):
    """CRC-8 computed with init 0xFF instead of 0x00."""
    rate, jit, gap = _timing(rng, None)
    return _render(_runs_for(msgs, gap, trits_fn=lambda m: _trits(m, lambda d: crc8(d, 0xFF))), rate, jit)


def _broken_pair_swapped(msgs, rng):
    """Sender puts v % 3 first and v // 3 second."""
    rate, jit, gap = _timing(rng, None)
    return _render(_runs_for(msgs, gap, trits_fn=lambda m: _trits(m, swap=True)), rate, jit)


def _broken_short_gap(msgs, rng):
    """Messages sent back to back with a 5 us gap (needs >= 10 us)."""
    rate, jit, _ = _timing(rng, None)
    return _render(_runs_for(msgs, lambda: 250), rate, jit)


def _broken_slow_clock(msgs, rng):
    """Sender's timer 12 % slow: every duration 12 % long."""
    _, jit, gap = _timing(rng, None)
    return _render(_runs_for(msgs, gap), 1.12, jit)


def _broken_short_start(msgs, rng):
    """START pulse sent as 3.0 us instead of 4.0 us."""
    rate, jit, gap = _timing(rng, None)
    return _render(_runs_for(msgs, gap, start=150), rate, jit)


BROKEN = {"crc_init_ff": _broken_crc_init, "pair_swapped": _broken_pair_swapped,
          "short_gap": _broken_short_gap, "slow_clock_12pct": _broken_slow_clock,
          "short_start": _broken_short_start}


# ------------------------------------------------------------ decoder

def _runs(samples):
    out = []
    prev, n = None, 0
    for s in samples:
        b = s & 1
        if b == prev:
            n += 1
        else:
            if prev is not None:
                out.append((prev, n))
            prev, n = b, 1
    if prev is not None:
        out.append((prev, n))
    return out


def _trit_of(n):
    for t, (lo, hi) in enumerate(TRIT_WIN):
        if lo <= n <= hi:
            return t
    return None


def _frame(trits):
    """trits -> (data, problem)."""
    if len(trits) % 2:
        return None, "odd number of trits"
    bits = []
    for i in range(0, len(trits), 2):
        a, b = trits[i], trits[i + 1]
        if a == 2 and b == 2:
            return None, "trit pair (2,2)"
        v = 3 * a + b
        bits += [v >> 2 & 1, v >> 1 & 1, v & 1]
    nb = len(bits) // 8
    pad = len(bits) - 8 * nb
    if nb < 2 or nb > MAX_BYTES + 1:
        return None, f"{nb} bytes in frame (2..16 allowed)"
    if pad > 2 or any(bits[8 * nb:]):
        return None, "bad padding"
    by = [int("".join(map(str, bits[8 * i:8 * i + 8])), 2) for i in range(nb)]
    if crc8(by[:-1]) != by[-1]:
        return None, "CRC mismatch"
    return by[:-1], None


def decode(samples):
    msgs, probs = [], []
    try:
        rs = _runs(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"bad input {e!r}"]
    if not rs:
        return [], []
    if rs[0][0] != 0:
        return [], ["capture starts high"]
    i = 1
    n = len(rs)
    while i < n:
        lvl, ln = rs[i]          # always a high run here (IDLE state)
        if i == n - 1:
            return msgs, probs + ["capture ends high (message cut off)"]
        if not (START_WIN[0] <= ln <= START_WIN[1]):
            return msgs, probs + [f"run {i}: high {ln} is not START"]
        i += 1
        trits = []
        while True:
            if i >= n:
                return msgs, probs + ["capture ends inside a frame (message cut off)"]
            lvl, ln = rs[i]
            if lvl == 0 and ln >= GAP_RX:
                break
            if lvl == 1 and i == n - 1:
                return msgs, probs + ["capture ends high (message cut off)"]
            t = _trit_of(ln)
            if t is None:
                return msgs, probs + [f"run {i}: {'high' if lvl else 'low'} {ln} out of tolerance"]
            trits.append(t)
            i += 1
        # rs[i] is the ending low run
        data, p = _frame(trits)
        if p:
            return msgs, probs + [f"frame {len(msgs)}: {p}"]
        msgs.append(data)
        i += 1
    return msgs, probs
