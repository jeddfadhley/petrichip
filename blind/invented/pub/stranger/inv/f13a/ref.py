"""f13a: QUINTRUN. One wire; every run (high or low) inside a frame is one
base-5 symbol given by its length; each byte travels as a 6-symbol block of
a single-error-correcting code over GF(5) (4 data digits + 2 checks).

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is the wire.
"""
import random   # noqa: F401

NAME = "QUINTRUN"
WIRES = ["LINE"]
IDLE = [1]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "fast_jitter", "slow_jitter"]

SYM_NOM = [40, 70, 100, 130, 160]          # samples, symbol 0..4
SYM_WIN = [(26, 54), (56, 84), (86, 114), (116, 144), (146, 174)]
START_NOM, START_WIN = 250, (220, 280)     # low
GAP_NOM, GAP_MIN_SEND, GAP_MIN = 500, 400, 300
JIT = 2


# ------------------------------------------------------------ code
def enc_block(v):
    d = [v // 125 % 5, v // 25 % 5, v // 5 % 5, v % 5]
    c1 = (-sum(d)) % 5
    c2 = (-sum((i + 1) * x for i, x in enumerate(d))) % 5
    return d + [c1, c2]


INV5 = {1: 1, 2: 3, 3: 2, 4: 4}


def dec_block(s):
    """6 symbols -> corrected value 0..624 (caller range-checks)."""
    s = list(s)
    a = (s[0] + s[1] + s[2] + s[3] + s[4]) % 5
    b = (s[0] + 2 * s[1] + 3 * s[2] + 4 * s[3] + s[5]) % 5
    if a == 0 and b:
        s[5] = (s[5] - b) % 5
    elif a:
        w = b * INV5[a] % 5
        pos = 4 if w == 0 else w - 1
        s[pos] = (s[pos] - a) % 5
    return s[0] * 125 + s[1] * 25 + s[2] * 5 + s[3]


def frame_symbols(msg):
    out = enc_block(len(msg))
    for v in msg:
        out += enc_block(v)
    return out


# ------------------------------------------------------------ messages
def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255] * 16, [167, 3]]
    while len(out) < n:
        k = rng.choice([1, 2, rng.randint(1, 16), 16])
        out.append([rng.randint(0, 255) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


# ------------------------------------------------------------ encoder
def _render(durs, lead, tail, rate, jit):
    """durs: list of (level, nominal samples) after the lead idle.
    rate: scale; jit(i) -> integer jitter of edge i."""
    edges = []
    t = 0.0
    for lvl, d in durs:
        edges.append((t, lvl))
        t += d
    end_nom = t
    out_levels = []
    pos = []
    for i, (t0, lvl) in enumerate(edges):
        pos.append(lead + int(round(t0 * rate)) + jit(i))
        out_levels.append(lvl)
    total = lead + int(round(end_nom * rate)) + tail
    samples = [IDLE[0]] * total
    for i, p in enumerate(pos):
        q = pos[i + 1] if i + 1 < len(pos) else total
        if out_levels[i] != IDLE[0]:
            for j in range(p, q):
                samples[j] = out_levels[i]
    return samples


def _durations(msgs, gapf, symf=None, startf=None):
    durs = []
    for mi, m in enumerate(msgs):
        syms = frame_symbols(m) if symf is None else symf(m)
        durs.append((0, START_NOM if startf is None else startf))
        lvl = 1
        for s in syms:
            durs.append((lvl, SYM_NOM[s]))
            lvl ^= 1
        if lvl == 0:                      # odd count (broken senders only)
            durs.append((0, SYM_NOM[0]))
        durs.append((1, gapf(mi)))
    return durs


def encode(msgs, rng, corner=None, symf=None, startf=None, gap=None, rate=None):
    if corner is None:
        r = 1 + rng.uniform(-RATE_TOL, RATE_TOL) if rate is None else rate
        jit = [rng.randint(-JIT, JIT) for _ in range(20000)]
        gapf = (lambda i: rng.randint(GAP_MIN_SEND, 1500)) if gap is None else (lambda i: gap)
        jf = lambda i: jit[i % len(jit)]      # noqa: E731
    else:
        r = {"nominal": 1.0, "fast": 1 - RATE_TOL, "slow": 1 + RATE_TOL,
             "fast_jitter": 1 - RATE_TOL, "slow_jitter": 1 + RATE_TOL}[corner]
        if corner.endswith("jitter"):
            sgn = -1 if corner.startswith("fast") else 1
            jf = lambda i: sgn * JIT * (1 if i % 2 else -1)   # noqa: E731
        else:
            jf = lambda i: 0                  # noqa: E731
        g = GAP_NOM if corner == "nominal" else GAP_MIN_SEND
        gapf = lambda i: g                    # noqa: E731
    durs = _durations(msgs, gapf, symf, startf)
    durs = [(1, 1200)] + durs                 # lead idle (edge 0 is at t=0)
    s = _render(durs, 0, 1200, r, lambda i: 0 if i == 0 else jf(i))
    return s


# ------------------------------------------------------------ broken senders
def _broken_lsd_first(msgs, rng):
    """Digits sent least significant first."""
    def symf(m):
        out = []
        for v in [len(m)] + list(m):
            b = enc_block(v)
            out += b[3::-1] + b[4:]
        return out
    return encode(msgs, rng, symf=symf)


def _broken_slow(msgs, rng):
    """Sender clock 12 % slow: long symbols fall outside their windows."""
    return encode(msgs, rng, rate=1.12)


def _broken_short_start(msgs, rng):
    """START pulse of 3 us instead of 5 us."""
    return encode(msgs, rng, startf=150)


def _broken_count_header(msgs, rng):
    """Header carries the count minus one."""
    def symf(m):
        out = enc_block(len(m) - 1)
        for v in m:
            out += enc_block(v)
        return out
    return encode(msgs, rng, symf=symf)


def _broken_short_gap(msgs, rng):
    """Only 4 us of idle between frames."""
    return encode(msgs, rng, gap=200)


BROKEN = {"lsd_first": _broken_lsd_first, "slow_clock": _broken_slow,
          "short_start": _broken_short_start, "count_minus_one": _broken_count_header,
          "short_gap": _broken_short_gap}


# ------------------------------------------------------------ decoder
def _runs(samples):
    out = []
    if not samples:
        return out
    prev = samples[0] & 1
    n = 0
    for s in samples:
        b = s & 1
        if b == prev:
            n += 1
        else:
            out.append((prev, n))
            prev, n = b, 1
    out.append((prev, n))
    return out


def _sym(n):
    for k, (lo, hi) in enumerate(SYM_WIN):
        if lo <= n <= hi:
            return k
    return None


def decode(samples):
    msgs, probs = [], []
    try:
        rs = _runs(samples)
    except Exception as e:                     # noqa: BLE001
        return [], [f"bad samples {e!r}"]
    if not rs:
        return [], []
    if rs[0][0] != 1:
        return [], ["capture does not begin idle (high)"]
    if rs[-1][0] != 1:
        return [], ["capture ends with the line low: cut off"]
    i = 1
    pos = rs[0][1]
    M = len(rs)
    while i < M:
        lvl, n = rs[i]                         # a low run after an idle high run
        if lvl != 0 or not (START_WIN[0] <= n <= START_WIN[1]):
            probs.append(f"at sample {pos}: low run of {n} is not a START")
            return msgs, probs
        pos += n
        i += 1

        def take(k):
            nonlocal i, pos
            syms = []
            for _ in range(k):
                if i >= M - 1:
                    return None, "frame cut off"
                lv, m = rs[i]
                s = _sym(m)
                if s is None:
                    return None, f"at sample {pos}: run of {m} samples is no symbol"
                syms.append(s)
                pos += m
                i += 1
            return syms, None
        syms, err = take(6)
        if err:
            probs.append(err)
            return msgs, probs
        cnt = dec_block(syms)
        if not 1 <= cnt <= 16:
            probs.append(f"header count {cnt} outside 1..16")
            return msgs, probs
        msg = []
        for _ in range(cnt):
            syms, err = take(6)
            if err:
                probs.append(err)
                return msgs, probs
            v = dec_block(syms)
            if v > 255:
                probs.append(f"block value {v} > 255")
                return msgs, probs
            msg.append(v)
        lv, m = rs[i]                          # high: end-of-frame gap
        if m < GAP_MIN:
            probs.append(f"at sample {pos}: high run of {m} after frame (< {GAP_MIN})")
            return msgs, probs
        msgs.append(msg)
        pos += m
        i += 1
    return msgs, probs
