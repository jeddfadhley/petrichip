"""f11a: STAIRCASE-RUNS. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

One wire, idle low. Each message opens with a 8-4-2-2 unit "staircase"
(16 units) from which the receiver learns the unit U; then every run, high
or low, is one base-4 digit coded as a run of 2..5 units; a 6-unit high
end pulse closes the message. See SPEC.md.
"""
import random   # noqa: F401

NAME = "STAIRCASE-RUNS"
WIRES = ["LINE"]
IDLE = [0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "mixed"]

U_MIN, U_NOM, U_MAX = 40, 80, 160      # samples (0.8, 1.6, 3.2 us)
S_LO, S_HI = 600, 2700                 # accepted staircase length (samples)
GAP_MIN = 1000                         # samples between messages
TRAIN = (8, 4, 2, 2)
END_UNITS = 6
JIT = 2


def crc8(data):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0x00], [0xFF] * 16]
    while len(out) < n:
        k = rng.randint(1, 16)
        out.append([rng.randrange(256) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def digits(msg):
    """Base-4 digits carried after the staircase."""
    n = len(msg)
    d = [(n - 1) >> 2 & 3, (n - 1) & 3]
    for b in msg + [crc8([n - 1] + list(msg))]:
        d += [b >> 6 & 3, b >> 4 & 3, b >> 2 & 3, b & 3]
    return d


def message_units(msg, train=TRAIN, end=END_UNITS, digit_units=None):
    du = digit_units or (lambda v: v + 2)
    return list(train) + [du(v) for v in digits(msg)] + [end]


def _render(plan, total_tail=GAP_MIN + 500):
    """plan: list of (start_sample_float, [run lengths float], jitter list).
    Builds samples with edges at rounded positions."""
    edges = []
    for t0, rl, jit in plan:
        t = t0
        pos = [t]
        for r in rl:
            t += r
            pos.append(t)
        for p, j in zip(pos, jit):
            edges.append(int(round(p)) + j)
    length = edges[-1] + total_tail
    out = [0] * length
    lvl = 0
    prev = 0
    for e in edges:
        if lvl:
            for i in range(prev, e):
                out[i] = 1
        lvl ^= 1
        prev = e
    return out


def _encode_units(unit_lists, us, gaps, jit_fn):
    """unit_lists: per message run lengths in units; us: U per message
    (samples, float); gaps: idle samples before each message; jit_fn(i)->
    jitter for edge i of a message."""
    plan = []
    t = 1000.0 + gaps[0]
    for ul, u, g in zip(unit_lists, us, gaps):
        rl = [k * u for k in ul]
        jit = [jit_fn(i) for i in range(len(rl) + 1)]
        plan.append((t, rl, jit))
        t += sum(rl)
        t += g
    return _render(plan)


def _timing(n, rng, corner):
    if corner == "nominal":
        return [U_NOM] * n, [2000] * n, (lambda i: 0)
    if corner == "fast":
        return [U_MIN * (1 - RATE_TOL)] * n, [GAP_MIN + 10] * n, (lambda i: JIT if i % 2 else -JIT)
    if corner == "slow":
        return [U_MAX * (1 + RATE_TOL)] * n, [GAP_MIN + 10] * n, (lambda i: -JIT if i % 2 else JIT)
    if corner == "mixed":
        us = [(U_MIN * (1 - RATE_TOL) if i % 2 else U_MAX * (1 + RATE_TOL)) for i in range(n)]
        return us, [GAP_MIN + 10] * n, (lambda i: JIT if (i // 2) % 2 else -JIT)
    r = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    us = [rng.uniform(U_MIN, U_MAX) * r for _ in range(n)]
    gaps = [rng.randint(GAP_MIN + 10, 4000) for _ in range(n)]
    return us, gaps, (lambda i: rng.randint(-JIT, JIT))


def encode(msgs, rng, corner=None):
    us, gaps, jf = _timing(len(msgs), rng, corner)
    return _encode_units([message_units(m) for m in msgs], us, gaps, jf)


# ------------------------------------------------------------ broken senders

def _rand(msgs, rng):
    return _timing(len(msgs), rng, None)


def _broken_crc_no_length(msgs, rng):
    """CRC computed over the data only, forgetting the length byte."""
    def ul(m):
        u = message_units(m)
        good = crc8([len(m) - 1] + m)
        bad = crc8(m)
        if bad == good:
            bad ^= 1
        tail = [bad >> 6 & 3, bad >> 4 & 3, bad >> 2 & 3, bad & 3]
        return u[:-5] + [v + 2 for v in tail] + [u[-1]]
    us, gaps, jf = _rand(msgs, rng)
    return _encode_units([ul(m) for m in msgs], us, gaps, jf)


def _broken_digit_offset(msgs, rng):
    """Digits coded as 1..4 units instead of 2..5 (off by one unit)."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode_units([message_units(m, digit_units=lambda v: v + 1) for m in msgs], us, gaps, jf)


def _broken_flat_training(msgs, rng):
    """Training sent as four equal 4-unit runs instead of 8-4-2-2."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode_units([message_units(m, train=(4, 4, 4, 4)) for m in msgs], us, gaps, jf)


def _broken_short_gap(msgs, rng):
    """Messages sent back to back with only 10 us between them."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode_units([message_units(m) for m in msgs], us, [500] * len(msgs), jf)


def _broken_too_fast(msgs, rng):
    """Unit of 0.6 us (30 samples): below the allowed range."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode_units([message_units(m) for m in msgs], [30.0] * len(msgs), gaps, jf)


def _broken_no_end(msgs, rng):
    """End pulse 3 units instead of 6."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode_units([message_units(m, end=3) for m in msgs], us, gaps, jf)


BROKEN = {
    "crc_without_length": _broken_crc_no_length,
    "digit_offset": _broken_digit_offset,
    "flat_training": _broken_flat_training,
    "short_gap": _broken_short_gap,
    "too_fast": _broken_too_fast,
    "short_end_pulse": _broken_no_end,
}


# ------------------------------------------------------------ strict decoder

def _units(n, S, allowed):
    """The k in allowed with |64 n - 4 k S| <= S (at most one), else None."""
    for k in allowed:
        if abs(64 * n - 4 * k * S) <= S:
            return k
    return None


def decode(samples):
    msgs, problems = [], []
    try:
        if not samples:
            return [], []
        prev = samples[0] & 1
        if prev != 0:
            return [], ["capture does not start at idle (low)"]
        edges = []
        for i, s in enumerate(samples):
            b = s & 1
            if b != prev:
                edges.append(i)
                prev = b
        i = 0
        E = len(edges)
        last_end = None
        while i < E:
            if last_end is not None and edges[i] - last_end < GAP_MIN:
                problems.append(f"gap of {edges[i] - last_end} samples before message at {edges[i]}")
                break
            if i + 4 >= E:
                problems.append(f"message at {edges[i]} cut off in the staircase")
                break
            S = edges[i + 4] - edges[i]
            if not (S_LO <= S <= S_HI):
                problems.append(f"staircase length {S} outside {S_LO}..{S_HI} at {edges[i]}")
                break
            bad = False
            for j, k in enumerate(TRAIN):
                n = edges[i + j + 1] - edges[i + j]
                if _units(n, S, (k,)) is None:
                    problems.append(f"staircase run {j} ({n} samples) is not {k} units at {edges[i + j]}")
                    bad = True
                    break
            if bad:
                break
            p = i + 4          # edge that starts the next run
            dig = []
            need = 2
            while len(dig) < need:
                if p + 1 >= E:
                    problems.append(f"message at {edges[i]} cut off")
                    bad = True
                    break
                n = edges[p + 1] - edges[p]
                k = _units(n, S, (2, 3, 4, 5))
                if k is None:
                    problems.append(f"run of {n} samples at {edges[p]} is not 2..5 units (S={S})")
                    bad = True
                    break
                dig.append(k - 2)
                p += 1
                if len(dig) == 2:
                    N = dig[0] * 4 + dig[1] + 1
                    need = 2 + 4 * N + 4
            if bad:
                break
            if p + 1 >= E:
                problems.append(f"message at {edges[i]} cut off before its end pulse")
                break
            n = edges[p + 1] - edges[p]
            if _units(n, S, (END_UNITS,)) is None:
                problems.append(f"end pulse of {n} samples at {edges[p]} is not {END_UNITS} units")
                break
            last_end = edges[p + 1]
            vals = []
            for q in range(2, len(dig), 4):
                a, b, c, d = dig[q:q + 4]
                vals.append(a << 6 | b << 4 | c << 2 | d)
            data, crc = vals[:-1], vals[-1]
            if crc8([N - 1] + data) != crc:
                problems.append(f"check failed at {edges[i]}: got {crc:#04x}, computed {crc8([N - 1] + data):#04x}")
                break
            msgs.append(data)
            i = p + 2
        return msgs, problems
    except Exception as e:   # noqa: BLE001
        return msgs, problems + [f"internal error {e!r}"]
