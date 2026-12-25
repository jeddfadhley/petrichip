"""f06a: TALLY. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

Clock bursts: the number of clock pulses in a burst (1-4) carries two bits of
a symbol, the data level held through the burst carries the third. 5-pulse
bursts are frame markers (data 1 = start, data 0 = end).
"""
import bisect
import random   # noqa: F401

NAME = "TALLY"
WIRES = ["CLK", "DAT"]
IDLE = [0, 0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "fast_jitter", "slow_jitter"]

# nominal durations, samples (20 ns)
T_HIGH = 50        # clock high
T_LOW = 50         # clock low between pulses of one burst
T_GAP = 200        # clock low between bursts of one message
T_MSG_MIN = 1000   # clock low between messages (sender minimum)
T_MSG_MAX = 2500
T_DSET = 100       # data changes this long before a burst's first rising edge
JIT = 2            # per-edge jitter, samples

# receiver windows (edge-index differences, inclusive)
HIGH_W = (40, 60)
SHORT_W = (40, 60)
GAP_W = (160, 240)
MSG_MIN = 600
DGUARD = 20

SEED = 0x5A


def check_byte(data):
    c = SEED
    for b in data:
        c = (((c << 1) | (c >> 7)) & 0xFF) ^ b
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255] * 15]
    while len(out) < n:
        k = rng.randint(1, 15)
        out.append([rng.randint(0, 255) for _ in range(k)])
    out = out[:n]
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def symbols_of(data, check=None):
    bs = list(data) + [check_byte(data) if check is None else check]
    bits = []
    for b in bs:
        bits += [(b >> (7 - i)) & 1 for i in range(8)]
    while len(bits) % 3:
        bits.append(0)
    return [bits[i] << 2 | bits[i + 1] << 1 | bits[i + 2] for i in range(0, len(bits), 3)]


def bursts_of(data, check=None):
    """[(pulses, data level)] for one message, markers included."""
    return [(5, 1)] + [((v >> 1) + 1, v & 1) for v in symbols_of(data, check)] + [(5, 0)]


def _render(edges, L):
    """edges: per wire, sorted toggle indices. Returns samples."""
    wires = []
    for k, es in enumerate(edges):
        lvl, pos, w = IDLE[k], 0, bytearray()
        for e in es:
            w += bytes([lvl]) * (e - pos)
            pos, lvl = e, 1 - lvl
        w += bytes([lvl]) * (L - pos)
        wires.append(w)
    return [a | (b << 1) for a, b in zip(wires[0], wires[1])]


def _timing(rng, corner):
    if corner is None:
        r = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
        return r, (lambda: rng.randint(-JIT, JIT)), (lambda: rng.randint(T_MSG_MIN, T_MSG_MAX))
    r = {"nominal": 1.0, "fast": 1 - RATE_TOL, "slow": 1 + RATE_TOL,
         "fast_jitter": 1 - RATE_TOL, "slow_jitter": 1 + RATE_TOL}[corner]
    if corner.endswith("_jitter"):
        flip = [0]

        def j():
            flip[0] ^= 1
            return JIT if flip[0] else -JIT
        return r, j, (lambda: T_MSG_MIN)
    return r, (lambda: 0), (lambda: 1500 if corner == "nominal" else T_MSG_MIN)


def _build(msg_bursts, rng, corner, gap=T_GAP, dset=T_DSET, high=T_HIGH, low=T_LOW):
    r, jit, mgap = _timing(rng, corner)
    ck, dt = [], []
    T = 1500.0
    lvl = 0
    for bursts in msg_bursts:
        for bi, (n, d) in enumerate(bursts):
            if d != lvl:
                dt.append(round((T - dset) * r) + jit())
                lvl = d
            for p in range(n):
                ck.append(round(T * r) + jit())
                ck.append(round((T + high) * r) + jit())
                T += high + low
            T += gap - low
        T += mgap() - gap
    L = round(T * r) + 1200
    return _render([sorted(ck), sorted(dt)], L)


def encode(msgs, rng, corner=None):
    return _build([bursts_of(m) for m in msgs], rng, corner)


# ---------------------------------------------------------------- broken senders
def _broken_check(msgs, rng):
    """Check byte computed without the 0x5A seed (starts from 0)."""
    def bad(m):
        c = 0
        for b in m:
            c = (((c << 1) | (c >> 7)) & 0xFF) ^ b
        if c == check_byte(m):
            c ^= 1
        return bursts_of(m, c)
    return _build([bad(m) for m in msgs], rng, None)


def _broken_late_data(msgs, rng):
    """Data updated on the first rising edge of a burst (no setup time)."""
    return _build([bursts_of(m) for m in msgs], rng, None, dset=4)


def _broken_no_end(msgs, rng):
    """End marker never sent: the sender just stops after the last symbol."""
    return _build([bursts_of(m)[:-1] for m in msgs], rng, None)


def _broken_short_gap(msgs, rng):
    """Bursts separated by 2 us instead of 4 us."""
    return _build([bursts_of(m) for m in msgs], rng, None, gap=100, dset=50)


def _broken_lsb_symbol(msgs, rng):
    """Pulse count taken from the low two bits of the symbol, data from the top bit."""
    def bad(m):
        return [(5, 1)] + [((v & 3) + 1, v >> 2) for v in symbols_of(m)] + [(5, 0)]
    return _build([bad(m) for m in msgs], rng, None)


BROKEN = {"check_unseeded": _broken_check, "data_no_setup": _broken_late_data,
          "no_end_marker": _broken_no_end, "short_symbol_gap": _broken_short_gap,
          "swapped_symbol_fields": _broken_lsb_symbol}


# ---------------------------------------------------------------- decoder
def _edges(samples, k):
    out = []
    prev = samples[0] >> k & 1
    for i, s in enumerate(samples):
        b = s >> k & 1
        if b != prev:
            out.append(i)
            prev = b
    return out


def _cls(n):
    if SHORT_W[0] <= n <= SHORT_W[1]:
        return "short"
    if GAP_W[0] <= n <= GAP_W[1]:
        return "gap"
    if n >= MSG_MIN:
        return "msg"
    return None


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:      # noqa: BLE001
        return [], [f"internal error {e!r}"]


def _decode(samples):
    if not samples:
        return [], ["empty capture"]
    s = [int(x) & 3 for x in samples]
    if s[0] != 0 or s[-1] != 0:
        return [], ["capture does not begin and end with both wires at 0"]
    ce = _edges(s, 0)
    de = _edges(s, 1)
    problems = []
    # clock: rises ce[0], ce[2], ...; falls ce[1], ce[3], ...
    rises, falls = ce[0::2], ce[1::2]
    for a, b in zip(rises, falls):
        if not HIGH_W[0] <= b - a <= HIGH_W[1]:
            problems.append(f"clock high {b - a} samples at {a}")
    lows = []          # class of the low run before rise j (j >= 1)
    for j in range(1, len(rises)):
        n = rises[j] - falls[j - 1]
        c = _cls(n)
        if c is None:
            problems.append(f"clock low {n} samples at {falls[j - 1]}")
        lows.append(c)
    # data edges
    for x in de:
        if s[x] & 1:
            problems.append(f"data edge at {x} while clock high")
            continue
        i = bisect.bisect_right(ce, x)
        a = ce[i - 1] if i > 0 else None
        b = ce[i] if i < len(ce) else None
        if a is not None and b is not None and _cls(b - a) == "short":
            problems.append(f"data edge at {x} inside a burst")
        elif (a is not None and x - a < DGUARD) or (b is not None and b - x < DGUARD):
            problems.append(f"data edge at {x} too close to a clock edge")
    if problems:
        return [], problems
    # bursts and messages
    groups, cur, burst = [], [], None
    for j, r in enumerate(rises):
        c = lows[j - 1] if j > 0 else "msg"
        if c == "short":
            burst[0] += 1
            continue
        if burst is not None:
            cur.append(tuple(burst))
        if c == "msg" and cur:
            groups.append(cur)
            cur = []
        burst = [1, s[r] >> 1 & 1]
    if burst is not None:
        cur.append(tuple(burst))
    if cur:
        groups.append(cur)
    msgs = []
    for g in groups:
        m, p = _message(g)
        problems += p
        if not p:
            msgs.append(m)
    return msgs, problems


def _message(g):
    if g[0] != (5, 1):
        return None, [f"message does not begin with a start marker (got {g[0]})"]
    if g[-1] != (5, 0) or len(g) < 2:
        return None, ["message cut off: no end marker"]
    syms = g[1:-1]
    for n, d in syms:
        if not 1 <= n <= 4:
            return None, [f"burst of {n} pulses inside a message"]
    S = len(syms)
    bits = []
    for n, d in syms:
        v = (n - 1) << 1 | d
        bits += [v >> 2 & 1, v >> 1 & 1, v & 1]
    K = len(bits) // 8
    if K < 2 or K > 16 or -(-8 * K // 3) != S:
        return None, [f"bad symbol count {S}"]
    if any(bits[8 * K:]):
        return None, ["padding bits not zero"]
    bs = [int("".join(map(str, bits[8 * i:8 * i + 8])), 2) for i in range(K)]
    if check_byte(bs[:-1]) != bs[-1]:
        return None, [f"check byte {bs[-1]:#04x} != {check_byte(bs[:-1]):#04x}"]
    return bs[:-1], []
