"""f12a: ABACUS. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

One wire, idle low. A frame is a SYNC high run, then a train of runs of
alternating level, each run one base-4 digit coded by its length
(50/75/100/125 samples), then a CLOSE high run and a low gap. The digits
are: a count digit (channels - 1), each channel's 16-bit value as 8 digits
(its time slot), and 4 check digits.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is the wire.
"""
import random   # noqa: F401

NAME = "ABACUS"
WIRES = ["LINE"]
IDLE = [0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "fast_jitter", "slow_jitter"]

DIGIT_LEN = [50, 75, 100, 125]          # nominal run length of digit 0..3
DIGIT_WIN = [(38, 62), (63, 87), (88, 112), (113, 137)]
SYNC_LEN, SYNC_WIN = 300, (270, 330)
CLOSE_LEN, CLOSE_WIN = 175, (155, 195)
GAP_NOM, GAP_MIN = 1000, 500
LEAD = 1200


# ------------------------------------------------------------ message <-> digits

def check_value(digits):
    s = 0
    for d in digits:
        s = (5 * s + d + 1) % 256
    return s


def to_digits(v, n):
    return [(v >> (2 * (n - 1 - k))) & 3 for k in range(n)]


def frame_digits(msg, lsb_first=False, bad_check=False):
    d = [len(msg) - 1]
    for v in msg:
        dd = to_digits(v, 8)
        d += dd[::-1] if lsb_first else dd
    c = check_value(d)
    if bad_check:
        c = check_value(d[1:])          # mistake: count digit left out of the check
    return d + to_digits(c, 4)


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [65535, 65535, 65535, 65535]]
    while len(out) < n:
        k = rng.randint(1, 4)
        out.append([rng.choice([0, 65535, rng.randrange(65536)]) if rng.random() < 0.2
                    else rng.randrange(65536) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 16 * len(msg)


# ------------------------------------------------------------ encoder

def _render(durations, rate, jit):
    """durations: [(level, nominal samples)] starting with idle low.
    Edge k (between run k and k+1) lands at round(T_k * rate) + jit(k)."""
    edges = []
    t = 0
    for k, (_, n) in enumerate(durations[:-1]):
        t += n
        edges.append(int(round(t * rate)) + jit(k))
    total = int(round((t + durations[-1][1]) * rate))
    out = []
    pos = 0
    for k, e in enumerate(edges):
        out += [durations[k][0]] * (e - pos)
        pos = e
    out += [durations[-1][0]] * max(0, total - pos)
    return out


def _durations(msgs, rng, gaps, sync_len=SYNC_LEN, close=True, **kw):
    seq = [(0, LEAD)]
    for i, m in enumerate(msgs):
        seq.append((1, sync_len))
        lvl = 0
        for d in frame_digits(m, **kw):
            seq.append((lvl, DIGIT_LEN[d]))
            lvl ^= 1
        if close:
            seq.append((1, CLOSE_LEN))
        seq.append((0, gaps(i)))
    # merge adjacent equal levels (only happens for broken senders)
    out = []
    for lvl, n in seq:
        if out and out[-1][0] == lvl:
            out[-1] = (lvl, out[-1][1] + n)
        else:
            out.append((lvl, n))
    out[-1] = (0, max(out[-1][1], LEAD))
    return out


def _timing(rng, corner):
    if corner == "nominal":
        return 1.0, (lambda k: 0), (lambda i: GAP_NOM)
    if corner == "fast":
        return 1 - RATE_TOL, (lambda k: 0), (lambda i: GAP_NOM)
    if corner == "slow":
        return 1 + RATE_TOL, (lambda k: 0), (lambda i: GAP_NOM)
    if corner == "fast_jitter":
        return 1 - RATE_TOL, (lambda k: 2 if k % 2 else -2), (lambda i: 600)
    if corner == "slow_jitter":
        return 1 + RATE_TOL, (lambda k: -2 if k % 2 else 2), (lambda i: 3000)
    rate = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    gl = [rng.randint(GAP_NOM, 3 * GAP_NOM) for _ in range(64)]
    jl = {}

    def jit(k):
        if k not in jl:
            jl[k] = rng.randint(-2, 2)
        return jl[k]
    return rate, jit, (lambda i: gl[i % 64])


def encode(msgs, rng, corner=None, **kw):
    rate, jit, gaps = _timing(rng, corner)
    return _render(_durations(msgs, rng, gaps, **kw), rate, jit)


def _broken_lsb_first(msgs, rng):
    """Sender puts each channel's digits least significant first."""
    return encode(msgs, rng, None, lsb_first=True)


def _broken_check_no_count(msgs, rng):
    """Sender leaves the count digit out of the check."""
    return encode(msgs, rng, None, bad_check=True)


def _broken_short_sync(msgs, rng):
    """Sender's sync is 4 us instead of 6 us."""
    return encode(msgs, rng, None, sync_len=200)


def _broken_no_close(msgs, rng):
    """Sender forgets the CLOSE pulse: the last digit runs into the gap."""
    return encode(msgs, rng, None, close=False)


def _broken_short_gap(msgs, rng):
    """Sender packs frames 4 us apart (gap below 10 us)."""
    rate, jit, _ = _timing(rng, None)
    return _render(_durations(msgs, rng, lambda i: 200), rate, jit)


BROKEN = {"lsb_first": _broken_lsb_first, "check_without_count": _broken_check_no_count,
          "short_sync": _broken_short_sync, "no_close": _broken_no_close,
          "short_gap": _broken_short_gap}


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
                out.append(n)
            prev, n = b, 1
    out.append(n)
    return out           # lengths; levels alternate starting from samples[0] & 1


def _digit(n):
    for d, (lo, hi) in enumerate(DIGIT_WIN):
        if lo <= n <= hi:
            return d
    return None


def decode(samples):
    msgs = []
    if not samples:
        return msgs, []
    if samples[0] & 1:
        return msgs, ["capture starts with the wire high"]
    if samples[-1] & 1:
        return msgs, ["cut off: capture ends with the wire high"]
    r = _runs(samples)
    last = len(r) - 1
    i = 1                                  # odd indices are high runs
    while i <= last:
        if not SYNC_WIN[0] <= r[i] <= SYNC_WIN[1]:
            return msgs, [f"run {i}: high run of {r[i]} samples is not a SYNC"]
        j = i + 1
        digits = []
        need = None
        while need is None or len(digits) < need:
            if j >= last:
                return msgs, ["cut off: frame not finished at end of capture"]
            d = _digit(r[j])
            if d is None:
                return msgs, [f"run {j}: {r[j]} samples is not a digit"]
            digits.append(d)
            if need is None:
                need = 5 + 8 * (d + 1)
            j += 1
        # j: CLOSE (high)
        if j >= last:
            return msgs, ["cut off: CLOSE missing at end of capture"]
        if not CLOSE_WIN[0] <= r[j] <= CLOSE_WIN[1]:
            return msgs, [f"run {j}: {r[j]} samples is not a CLOSE"]
        j += 1
        if r[j] < GAP_MIN:
            return msgs, [f"run {j}: gap of {r[j]} samples (< {GAP_MIN})"
                          + (" (cut off)" if j == last else "")]
        body, chk = digits[:-4], digits[-4:]
        c = 0
        for d in chk:
            c = c * 4 + d
        if c != check_value(body):
            return msgs, [f"frame {len(msgs)}: check {c} != {check_value(body)}"]
        n = body[0] + 1
        vals = []
        for k in range(n):
            v = 0
            for d in body[1 + 8 * k: 9 + 8 * k]:
                v = v * 4 + d
            vals.append(v)
        msgs.append(vals)
        i = j + 1
    return msgs, []
