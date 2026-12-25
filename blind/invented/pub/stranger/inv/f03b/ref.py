"""f03b: TESSERA. Fixed 4 us symbol period; each symbol is a low pulse of one
of four widths (2 bits) followed by high fill; a long START low; a weighted
mod-16 check. See SPEC.md. Samples: one int per 20 ns; bit 0 is LINE.
"""
import random   # noqa: F401

NAME = "TESSERA"
WIRES = ["LINE"]
IDLE = [1]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow"]

PERIOD = 200                          # 4.0 us
LOW = (40, 80, 120, 160)              # symbol 0..3 low widths
START_LOW, START_HIGH = 400, 100
GAP_NOM, GAP_MIN, GAP_MAX_RANDOM = 1000, 800, 3000
EDGE_IDLE = 2000

LOW_WIN = ((33, 47), (72, 88), (111, 129), (150, 170))
PERIOD_WIN = (186, 214)
START_LOW_WIN = (372, 428)
START_HIGH_WIN = (88, 112)
GAP_RX = 600

MAX_VALS = 9


def check(syms, weights=lambda i: 2 * i + 1):
    return sum(weights(i) * s for i, s in enumerate(syms)) % 16


def messages(rng):
    n = rng.randint(8, 16)
    out = [{"ch": 0, "vals": [0]}, {"ch": 15, "vals": [4095] * MAX_VALS}]
    while len(out) < n:
        k = rng.choice((1, 2, rng.randint(1, MAX_VALS), MAX_VALS))
        out.append({"ch": rng.randrange(16),
                    "vals": [rng.choice((0, 4095, rng.randrange(4096))) for _ in range(k)]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 4 + 12 * len(msg["vals"])


def _digits(v, n, lsb_first=False):
    d = [(v >> (2 * (n - 1 - i))) & 3 for i in range(n)]
    return d[::-1] if lsb_first else d


def _symbols(m, chk=check, lsb_first=False):
    s = _digits(m["ch"], 2)
    for v in m["vals"]:
        s += _digits(v, 6, lsb_first)
    k = chk(s)
    return s + [k >> 2, k & 3]


def _runs_for(msgs, gap_fn, sym_fn=_symbols, high_fn=lambda lo: PERIOD - lo, start_low=START_LOW):
    rs = []
    for i, m in enumerate(msgs):
        rs += [(0, start_low), (1, START_HIGH)]
        syms = sym_fn(m)
        for j, s in enumerate(syms):
            rs.append((0, LOW[s]))
            if j < len(syms) - 1:
                rs.append((1, high_fn(LOW[s])))
        if i < len(msgs) - 1:
            rs.append((1, gap_fn()))
    return rs


def _render(rs, rate, jit):
    edges = []
    t = 0
    for k, (lvl, n) in enumerate(rs):
        edges.append(EDGE_IDLE + int(round(t * rate)) + jit(k))
        t += n
    edges.append(EDGE_IDLE + int(round(t * rate)) + jit(len(rs)))
    out = [1] * edges[0]
    for k, (lvl, n) in enumerate(rs):
        out.extend([lvl] * (edges[k + 1] - edges[k]))
    out.extend([1] * EDGE_IDLE)
    return out


def _timing(rng, corner):
    if corner == "nominal":
        return 1.0, (lambda k: 0), (lambda: GAP_NOM)
    if corner == "fast":
        return 1 - RATE_TOL, (lambda k: 2 if k % 2 == 0 else -2), (lambda: GAP_MIN)
    if corner == "slow":
        return 1 + RATE_TOL, (lambda k: -2 if k % 2 == 0 else 2), (lambda: GAP_MAX_RANDOM)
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

def _broken_check_from_zero(msgs, rng):
    """Check weights counted 2i instead of 2i+1."""
    rate, jit, gap = _timing(rng, None)
    sym = lambda m: _symbols(m, chk=lambda s: check(s, lambda i: 2 * i))  # noqa: E731
    return _render(_runs_for(msgs, gap, sym_fn=sym), rate, jit)


def _broken_fixed_high(msgs, rng):
    """Sender keeps the high fill at a constant 2 us instead of completing 4 us."""
    rate, jit, gap = _timing(rng, None)
    return _render(_runs_for(msgs, gap, high_fn=lambda lo: 100), rate, jit)


def _broken_lsb_first(msgs, rng):
    """Values sent least significant symbol first (check computed on what is sent)."""
    rate, jit, gap = _timing(rng, None)
    sym = lambda m: _symbols(m, lsb_first=True)  # noqa: E731
    return _render(_runs_for(msgs, gap, sym_fn=sym), rate, jit)


def _broken_short_start(msgs, rng):
    """START low sent as 6 us instead of 8 us."""
    rate, jit, gap = _timing(rng, None)
    return _render(_runs_for(msgs, gap, start_low=300), rate, jit)


def _broken_fast_clock(msgs, rng):
    """Sender's timer 8 % fast: every duration 8 % short."""
    _, jit, gap = _timing(rng, None)
    return _render(_runs_for(msgs, gap), 0.92, jit)


BROKEN = {"check_weights_2i": _broken_check_from_zero, "fixed_high_fill": _broken_fixed_high,
          "lsb_first": _broken_lsb_first, "short_start": _broken_short_start,
          "fast_clock_8pct": _broken_fast_clock}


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


def _sym_of(n):
    for s, (lo, hi) in enumerate(LOW_WIN):
        if lo <= n <= hi:
            return s
    return None


def _frame(syms):
    n = len(syms)
    if n < 10 or (n - 4) % 6 or (n - 4) // 6 > MAX_VALS:
        return None, f"{n} symbols (10, 16, ..., 58 allowed)"
    body, k = syms[:-2], syms[-2] * 4 + syms[-1]
    if check(body) != k:
        return None, "check mismatch"
    ch = body[0] * 4 + body[1]
    vals = []
    for i in range(2, len(body), 6):
        v = 0
        for d in body[i:i + 6]:
            v = v * 4 + d
        vals.append(v)
    return {"ch": ch, "vals": vals}, None


def decode(samples):
    msgs = []
    try:
        rs = _runs(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"bad input {e!r}"]
    if not rs:
        return [], []
    if rs[0][0] != 1:
        return [], ["capture starts low"]
    n = len(rs)
    i = 1
    while i < n:
        ln = rs[i][1]                      # a low run (IDLE state)
        if i == n - 1:
            return msgs, ["capture ends low (message cut off)"]
        if not (START_LOW_WIN[0] <= ln <= START_LOW_WIN[1]):
            return msgs, [f"run {i}: low {ln} is not START"]
        hn = rs[i + 1][1]
        if i + 1 == n - 1 or not (START_HIGH_WIN[0] <= hn <= START_HIGH_WIN[1]):
            return msgs, [f"run {i + 1}: high {hn} after START out of tolerance or cut off"]
        i += 2
        syms = []
        while True:
            if i >= n:
                return msgs, ["capture ends inside a frame (message cut off)"]
            lo = rs[i][1]                  # a low run
            if i == n - 1:
                return msgs, ["capture ends low (message cut off)"]
            s = _sym_of(lo)
            if s is None:
                return msgs, [f"run {i}: low {lo} out of tolerance"]
            syms.append(s)
            hi = rs[i + 1][1]
            if hi >= GAP_RX:
                break
            if not (PERIOD_WIN[0] <= lo + hi <= PERIOD_WIN[1]):
                return msgs, [f"run {i + 1}: period {lo + hi} out of tolerance"]
            i += 2
        m, p = _frame(syms)
        if p:
            return msgs, [f"frame {len(msgs)}: {p}"]
        msgs.append(m)
        i += 2
    return msgs, []
