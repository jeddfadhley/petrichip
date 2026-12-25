"""f02b: RATIOSTROBE. The inventor's reference: messages, encoder, broken
encoders, strict decoder (see SPEC.md in this folder).

Two wires, both idle low. STB toggles once per slot (each STB edge,
rising or falling, starts a slot). In every slot DAT carries one pulse at
one of 8 positions; the receiver reads the position as a FRACTION of that
slot's own length (ratiometric), so the sender's clock may be off by 10 %.
"""
import random   # noqa: F401  (encode gets an rng; do not use the global one)

NAME = "RATIOSTROBE"
WIRES = ["STB", "DAT"]
IDLE = [0, 0]
RATE_TOL = 0.10
CORNERS = ["nominal", "fast", "slow"]

SLOT = 600                 # nominal slot, samples (12 us)
U = SLOT // 10             # position unit: digit k rises at (k+1)*U
W = 40                     # DAT pulse width, samples
T_MIN, T_MAX = 530, 670    # accepted slot length
W_MIN, W_MAX = 31, 49      # accepted DAT pulse width
GAP_MIN = 2000             # frame end -> next frame start (STB edges)
CHECK_INIT = 0x5A3
MAX_WORDS = 8
OFFSET = 1500
TAIL = 2000


def rotl5(c):
    return ((c << 5) | (c >> 7)) & 0xFFF


def check(h, words, init=CHECK_INIT, with_header=True):
    c = init
    for x in ([h] if with_header else []) + list(words):
        c = rotl5(c) ^ x
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [4095] * MAX_WORDS, [rng.randrange(4096) for _ in range(MAX_WORDS)],
           [4095, 0]]
    while len(out) < n:
        L = rng.randint(1, MAX_WORDS)
        out.append([rng.randrange(4096) for _ in range(L)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 12 * len(msg)


def _octal(w, lsb_first=False):
    d = [(w >> 9) & 7, (w >> 6) & 7, (w >> 3) & 7, w & 7]
    return d[::-1] if lsb_first else d


def digits_of(msg, header_n=False, lsb_first=False, with_header=True):
    n = len(msg)
    h = (n % 8) if header_n else n - 1
    out = [h]
    for w in msg:
        out += _octal(w, lsb_first)
    out += _octal(check(n - 1, msg, with_header=with_header), lsb_first)
    return out


def _timing(rng, corner, rate=None):
    if corner is None:
        r = rng.uniform(1 - RATE_TOL, 1 + RATE_TOL)
        js = lambda: rng.uniform(-2, 2)          # noqa: E731
        jr = lambda: rng.uniform(-2, 2)          # noqa: E731
        jf = lambda: rng.uniform(-2, 2)          # noqa: E731
        gap = lambda: rng.uniform(3000, 5000)    # noqa: E731
    elif corner == "nominal":
        r, js, jr, jf, gap = 1.0, (lambda: 0), (lambda: 0), (lambda: 0), (lambda: 4000)
    elif corner == "fast":
        r, js, jr, jf, gap = 1 - RATE_TOL, (lambda: 0), (lambda: 2), (lambda: -2), (lambda: 3000)
    elif corner == "slow":
        r, js, jr, jf, gap = 1 + RATE_TOL, (lambda: 0), (lambda: -2), (lambda: 2), (lambda: 5000)
    else:
        raise ValueError(corner)
    if rate is not None:
        r = rate
    return r, js, jr, jf, gap


def _build(msgs, rng, corner=None, rate=None, pos_base=1, **dk):
    r, js, jr, jf, gap = _timing(rng, corner, rate)
    stb, dat = [], []
    t0 = float(OFFSET)
    for msg in msgs:
        dg = digits_of(msg, **dk)
        D = len(dg)
        for j in range(D + 1):
            stb.append(int(round(t0 + r * SLOT * j + js())))
        for j, k in enumerate(dg):
            t = SLOT * j + U * (k + pos_base)
            dat.append((int(round(t0 + r * t + jr())), int(round(t0 + r * (t + W) + jf()))))
        t0 = t0 + r * (SLOT * D + gap())
    total = max(stb[-1], dat[-1][1]) + TAIL
    out = [0] * total
    for i in range(0, len(stb), 2):
        a, b = stb[i], stb[i + 1]
        out[a:b] = [1] * (b - a)
    for a, b in dat:
        for i in range(a, b):
            out[i] |= 2
    return out


def encode(msgs, rng, corner=None):
    return _build(msgs, rng, corner)


def _broken_header_n(msgs, rng):
    """Header digit carries n (mod 8) instead of n - 1."""
    return _build(msgs, rng, None, header_n=True)


def _broken_zero_based(msgs, rng):
    """Digit k placed at k*U instead of (k+1)*U after the slot edge."""
    return _build(msgs, rng, None, pos_base=0)


def _broken_lsb_first(msgs, rng):
    """Octal digits of every word sent least significant first."""
    return _build(msgs, rng, None, lsb_first=True)


def _broken_fast(msgs, rng):
    """Oscillator 20 % fast: slots of 480 samples."""
    return _build(msgs, rng, None, rate=0.80)


def _broken_check_no_header(msgs, rng):
    """Check computed over the words only, header digit left out."""
    return _build(msgs, rng, None, with_header=False)


BROKEN = {"header_n": _broken_header_n, "zero_based_positions": _broken_zero_based,
          "digits_lsb_first": _broken_lsb_first, "fast_20pct": _broken_fast,
          "check_without_header": _broken_check_no_header}


def _edges(samples, bit):
    prev = samples[0] >> bit & 1
    first = prev
    e = []
    ap = e.append
    last_s = samples[0]
    for i, s in enumerate(samples):
        if s == last_s:
            continue
        last_s = s
        b = s >> bit & 1
        if b != prev:
            ap(i)
            prev = b
    return first, e, prev


def _digit(d, T):
    for k in range(8):
        if 4 * abs(10 * d - (k + 1) * T) <= T:
            return k
    return None


def _decode(samples):
    if not samples:
        return [], []
    f_s, es, l_s = _edges(samples, 0)
    f_d, ed, l_d = _edges(samples, 1)
    if f_s or f_d:
        return [], ["capture does not begin with both wires low"]
    problems = []
    if l_s or l_d:
        problems.append("capture ends with a wire high: cut off")
    dr, df = ed[0::2], ed[1::2]
    for a, b in zip(dr, df):
        if not W_MIN <= b - a <= W_MAX:
            problems.append(f"DAT pulse at {a}: width {b - a} outside {W_MIN}..{W_MAX}")
            return [], problems
    msgs = []
    j, p, last_end = 0, 0, None
    while j < len(es):
        s0 = es[j]
        if last_end is not None and s0 - last_end < GAP_MIN:
            problems.append(f"STB edge at {s0}: only {s0 - last_end} samples after frame end")
            return msgs, problems
        if p < len(dr) and dr[p] < s0:
            problems.append(f"DAT pulse at {dr[p]} outside a frame")
            return msgs, problems
        dg, D = [], None
        while D is None or len(dg) < D:
            if j + 1 >= len(es):
                problems.append(f"frame from {s0} cut off after {len(dg)} slots")
                return msgs, problems
            a, b = es[j], es[j + 1]
            T = b - a
            if not T_MIN <= T <= T_MAX:
                problems.append(f"slot at {a}: length {T} outside {T_MIN}..{T_MAX}")
                return msgs, problems
            q = p
            while q < len(dr) and dr[q] < b:
                q += 1
            if q - p != 1:
                problems.append(f"slot at {a}: {q - p} DAT pulses (exactly 1 required)")
                return msgs, problems
            if p >= len(df) or df[p] >= b:
                problems.append(f"slot at {a}: DAT pulse does not end inside the slot")
                return msgs, problems
            k = _digit(dr[p] - a, T)
            if k is None:
                problems.append(f"slot at {a}: DAT edge at {dr[p] - a}/{T} is not a valid position")
                return msgs, problems
            dg.append(k)
            if D is None:
                D = 4 * (k + 1) + 5
            p, j = p + 1, j + 1
        last_end = es[j]
        j += 1
        n = dg[0] + 1
        vals = [dg[1 + 4 * i] * 512 + dg[2 + 4 * i] * 64 + dg[3 + 4 * i] * 8 + dg[4 + 4 * i]
                for i in range(n + 1)]
        words, chk = vals[:n], vals[n]
        if check(dg[0], words) != chk:
            problems.append(f"frame from {s0}: check {chk} != computed {check(dg[0], words)}")
            return msgs, problems
        msgs.append(words)
    if p < len(dr):
        problems.append(f"DAT pulse at {dr[p]} outside a frame")
    return msgs, problems


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:   # noqa: BLE001
        return [], [f"decoder failure {e!r}"]
