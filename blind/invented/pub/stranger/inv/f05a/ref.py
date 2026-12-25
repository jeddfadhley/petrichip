"""f05a: GAPQUAD-251. One wire, idle high. A long low start pulse, then
dibits carried as the length of a high gap (1..4 units) closed by a 1-unit
low pulse; the frame is protected by a position-weighted dibit sum mod 251.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is DATA.
"""
import random   # noqa: F401

NAME = "GAPQUAD-251"
WIRES = ["DATA"]
IDLE = [1]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "jitter"]

T = 40                 # unit, samples (800 ns)
END_MIN = 400          # a high run this long or longer ends a frame / is idle
GAP_NOM = 20 * T       # sender's nominal idle between frames
LEAD = 2000            # idle at start and end of encode()
MOD = 251


def window(n):
    """Accepted run lengths (inclusive) for a nominal n units."""
    return (T * n - 8 - 2 * n, T * n + 8 + 2 * n)


WIN = {n: window(n) for n in (1, 2, 3, 4)}


def cls(L):
    for n, (lo, hi) in WIN.items():
        if lo <= L <= hi:
            return n
    return 0


# ------------------------------------------------------------ messages
def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255] * 16]
    out.append([rng.randrange(256) for _ in range(16)])
    out.append([0] * 16)
    while len(out) < n:
        out.append([rng.randrange(256) for _ in range(rng.randint(1, 16))])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


# ------------------------------------------------------------ check
def dibits(data, lsb_first=False):
    out = []
    for b in data:
        d = [(b >> 6) & 3, (b >> 4) & 3, (b >> 2) & 3, b & 3]
        out += d[::-1] if lsb_first else d
    return out


def check(ds):
    return sum((k + 1) * (d + 1) for k, d in enumerate(ds)) % MOD


def frame_symbols(data, lsb_first=False, chk=check):
    ds = dibits(data)
    c = chk(ds)
    sent = dibits(data, lsb_first)
    return sent + [(c >> 6) & 3, (c >> 4) & 3, (c >> 2) & 3, c & 3]


# ------------------------------------------------------------ encoder
def _timing(rng, corner, tol=RATE_TOL):
    if corner is None:
        r = 1 + rng.uniform(-tol, tol)
        return r, (lambda i: rng.randint(-2, 2)), (lambda: rng.randint(GAP_NOM, 2 * GAP_NOM))
    r = {"nominal": 1.0, "fast": 1 - tol, "slow": 1 + tol, "jitter": 1.0}[corner]
    if corner == "jitter":
        return r, (lambda i: 2 if i % 2 else -2), (lambda: GAP_NOM)
    return r, (lambda i: 0), (lambda: GAP_NOM)


def _render(edges_nom, end_nom, r, jit):
    """edges_nom: nominal edge times (samples) of the DATA wire, which starts
    high and toggles at each edge."""
    times = []
    for i, t in enumerate(edges_nom):
        times.append(int(round(t * r)) + jit(i))
    total = int(round(end_nom * r))
    out = []
    lvl, pos = 1, 0
    for t in times:
        out += [lvl] * (t - pos)
        pos = t
        lvl ^= 1
    out += [lvl] * (total - pos)
    return out


def _edges(frames, gap, start_low=4 * T, no_term=False):
    """frames: list of symbol lists. Returns nominal edges and end time."""
    e, t = [], LEAD
    for fi, syms in enumerate(frames):
        if fi:
            t += gap()
        e.append(t)                 # fall: start pulse
        t += start_low
        e.append(t)                 # rise
        for j, d in enumerate(syms):
            t += (d + 1) * T
            if no_term and j == len(syms) - 1:
                break
            e.append(t)             # fall: pulse closing the gap
            t += T
            e.append(t)             # rise
    return e, t + LEAD


def encode(msgs, rng, corner=None):
    r, jit, gap = _timing(rng, corner)
    e, end = _edges([frame_symbols(m) for m in msgs], gap)
    return _render(e, end, r, jit)


# ------------------------------------------------------------ broken
def _b_unweighted(msgs, rng):
    r, jit, gap = _timing(rng, None)
    fr = [frame_symbols(m, chk=lambda ds: sum(d + 1 for d in ds) % MOD) for m in msgs]
    e, end = _edges(fr, gap)
    return _render(e, end, r, jit)


def _b_lsb_dibit(msgs, rng):
    r, jit, gap = _timing(rng, None)
    e, end = _edges([frame_symbols(m, lsb_first=True) for m in msgs], gap)
    return _render(e, end, r, jit)


def _b_slow(msgs, rng):
    e, end = _edges([frame_symbols(m) for m in msgs], lambda: GAP_NOM)
    return _render(e, end, 1.12, lambda i: 0)


def _b_short_gap(msgs, rng):
    r, jit, gap = _timing(rng, None)
    e, end = _edges([frame_symbols(m) for m in msgs], lambda: 6 * T)
    return _render(e, end, r, jit)


def _b_no_term(msgs, rng):
    r, jit, gap = _timing(rng, None)
    e, end = _edges([frame_symbols(m) for m in msgs], gap, no_term=True)
    return _render(e, end, r, jit)


BROKEN = {"unweighted_check": _b_unweighted, "lsb_dibit_first": _b_lsb_dibit,
          "rate_12pct_slow": _b_slow, "gap_too_short": _b_short_gap,
          "no_closing_pulse": _b_no_term}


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


def _frame(syms):
    m = len(syms)
    if m % 4 or not 8 <= m <= 68:
        return None, f"{m} symbols (must be a multiple of 4, 8..68)"
    data = [syms[i] << 6 | syms[i + 1] << 4 | syms[i + 2] << 2 | syms[i + 3]
            for i in range(0, m - 4, 4)]
    got = syms[-4] << 6 | syms[-3] << 4 | syms[-2] << 2 | syms[-1]
    want = check(syms[:-4])
    if got != want:
        return None, f"check {got} != computed {want}"
    return data, None


def _decode(samples):
    if not samples:
        return [], ["empty capture"]
    rs = _runs(samples)
    starts = [0]
    for lvl, n in rs:
        starts.append(starts[-1] + n)
    msgs, probs = [], []
    N = len(rs)

    def resync(i):
        # skip to just after the next high run >= END_MIN at or after i
        while i < N and not (rs[i][0] == 1 and rs[i][1] >= END_MIN):
            i += 1
        return i + 1

    if rs[0][0] != 1:
        probs.append("capture does not start high")
        i = resync(0)
    else:
        if rs[0][1] < END_MIN:
            probs.append(f"leading idle {rs[0][1]} < {END_MIN} samples")
        i = 1
    while i < N:
        lvl, L = rs[i]          # always a low run here
        at = starts[i]
        if i == N - 1:
            probs.append(f"@{at}: capture ends low (cut off)")
            break
        if cls(L) != 4:
            probs.append(f"@{at}: start pulse {L} samples, not {WIN[4]}")
            i = resync(i)
            continue
        i += 1
        syms, bad = [], None
        while True:
            lvl, L = rs[i]      # a high run
            if L >= END_MIN:
                i += 1
                break
            if i == N - 1:
                bad = f"@{starts[i]}: capture ends during a frame (cut off)"
                i += 1
                break
            c = cls(L)
            if not c:
                bad = f"@{starts[i]}: high run {L} samples is no gap length"
                i = resync(i)
                break
            syms.append(c - 1)
            i += 1
            lvl, L = rs[i]      # a low run
            if i == N - 1:
                bad = f"@{starts[i]}: capture ends low (cut off)"
                i += 1
                break
            if cls(L) != 1:
                bad = f"@{starts[i]}: low pulse {L} samples, not {WIN[1]}"
                i = resync(i)
                break
            i += 1
        if bad:
            probs.append(bad)
            continue
        data, err = _frame(syms)
        if err:
            probs.append(f"frame @{at}: {err}")
        else:
            msgs.append(data)
    return msgs, probs


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:      # noqa: BLE001
        return [], [f"decoder error {e!r}"]
