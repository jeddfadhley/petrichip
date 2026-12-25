"""f02a: HEXPAIR. The inventor's reference: messages, encoder, broken
encoders, strict decoder (see SPEC.md in this folder).

One wire, idle low. Six pulse positions per slot; two slots form a pair
code 0..35 (0..31 = a 5-bit symbol, 35 = END, 32..34 reserved). The
receiver decodes each slot from the interval since the previous rising
edge, so the absolute slot grid never has to be tracked.
"""
import random   # noqa: F401  (encode gets an rng; do not use the global one)

NAME = "HEXPAIR"
WIRES = ["LINE"]
IDLE = [0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow"]

P = 100          # position step, samples (2 us)
SLOT = 6 * P     # slot length, samples
W = 40           # pulse width, samples
W_MIN, W_MAX = 33, 47
GAP_MIN = 3000   # END rising edge -> next lead rising edge, samples
END = 35
MAX_SYMS = 25
OFFSET = 1500    # idle before the first lead (not scaled)
TAIL = 2000      # idle after the last pulse


def crc5(syms, init=31):
    c = init
    for d in syms:
        for bit in range(4, -1, -1):
            fb = ((c >> 4) ^ (d >> bit)) & 1
            c = (c << 1) & 31
            if fb:
                c ^= 0b00101
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [31] * MAX_SYMS, [rng.randrange(32) for _ in range(MAX_SYMS)],
           [31, 0, 31, 0]]
    while len(out) < n:
        L = rng.randint(1, MAX_SYMS)
        out.append([rng.randrange(32) for _ in range(L)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 5 * len(msg)


def _codes(msg, init=31, end=True):
    codes = list(msg) + [crc5(msg, init)]
    if end:
        codes.append(END)
    return codes


def _positions(codes, swap=False):
    pos = []
    for c in codes:
        a, b = c // 6, c % 6
        pos += [b, a] if swap else [a, b]
    return pos


def _nominal_rises(pos):
    """Rising-edge times relative to the lead pulse, in nominal samples."""
    return [0] + [SLOT * (j + 1) + P * p for j, p in enumerate(pos)]


def _timing(rng, corner, rate=None):
    if corner is None:
        r = rng.uniform(1 - RATE_TOL, 1 + RATE_TOL)
        jr = lambda: rng.uniform(-2, 2)          # noqa: E731
        jf = lambda: rng.uniform(-2, 2)          # noqa: E731
        gap = lambda: rng.uniform(4000, 6000)    # noqa: E731
    elif corner == "nominal":
        r, jr, jf, gap = 1.0, (lambda: 0), (lambda: 0), (lambda: 5000)
    elif corner == "fast":
        r, jr, jf, gap = 1 - RATE_TOL, (lambda: 2), (lambda: -2), (lambda: 4000)
    elif corner == "slow":
        r, jr, jf, gap = 1 + RATE_TOL, (lambda: -2), (lambda: 2), (lambda: 6000)
    else:
        raise ValueError(corner)
    if rate is not None:
        r = rate
    return r, jr, jf, gap


def _build(msgs, rng, corner=None, width=W, rate=None, init=31, end=True, swap=False):
    r, jr, jf, gap = _timing(rng, corner, rate)
    pulses = []
    t0 = float(OFFSET)
    for msg in msgs:
        rises = _nominal_rises(_positions(_codes(msg, init, end), swap))
        for t in rises:
            a = int(round(t0 + r * t + jr()))
            b = int(round(t0 + r * (t + width) + jf()))
            pulses.append((a, b))
        t0 = t0 + r * (rises[-1] + gap())
    total = pulses[-1][1] + TAIL if pulses else OFFSET + TAIL
    out = [0] * total
    for a, b in pulses:
        out[a:b] = [1] * (b - a)
    return out


def encode(msgs, rng, corner=None):
    return _build(msgs, rng, corner)


def _broken_crc_init0(msgs, rng):
    """Check register started at 0 instead of 31."""
    return _build(msgs, rng, None, init=0)


def _broken_wide(msgs, rng):
    """Pulses 1.2 us wide instead of 0.8 us."""
    return _build(msgs, rng, None, width=60)


def _broken_no_end(msgs, rng):
    """The END pair is never sent."""
    return _build(msgs, rng, None, end=False)


def _broken_slow(msgs, rng):
    """Oscillator 7 % slow."""
    return _build(msgs, rng, None, rate=1.07)


def _broken_pair_swap(msgs, rng):
    """The two slots of every pair sent in the wrong order (b, a)."""
    return _build(msgs, rng, None, swap=True)


BROKEN = {"crc_init0": _broken_crc_init0, "wide_pulses": _broken_wide,
          "no_end": _broken_no_end, "slow_7pct": _broken_slow,
          "pair_swap": _broken_pair_swap}


def _edges(samples, bit):
    """(level of the first sample, indices i where sample i differs from i-1)."""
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


def _slot_k(m):
    for k in range(1, 12):
        if abs(m - P * k) <= 4 * k + 6:
            return k
    return None


def _decode(samples):
    if not samples:
        return [], []
    first, edges, last = _edges(samples, 0)
    if first != 0:
        return [], ["capture does not begin with LINE low"]
    problems = []
    rises, falls = edges[0::2], edges[1::2]
    if last != 0:
        problems.append("capture ends with LINE high: cut off")
    for a, b in zip(rises, falls):
        if not W_MIN <= b - a <= W_MAX:
            problems.append(f"pulse at {a}: width {b - a} outside {W_MIN}..{W_MAX}")
            return [], problems
    msgs = []
    i, last_end = 0, None
    while i < len(rises):
        lead = rises[i]
        if last_end is not None and lead - last_end < GAP_MIN:
            problems.append(f"rising edge at {lead}: only {lead - last_end} samples after END")
            return msgs, problems
        a, prev, i = 0, lead, i + 1
        syms, pair, ended = [], [], False
        while i < len(rises):
            m = rises[i] - prev
            k = _slot_k(m)
            if k is None:
                problems.append(f"rising edge at {rises[i]}: interval {m} not a valid slot interval")
                return msgs, problems
            b = a + k - 6
            if not 0 <= b <= 5:
                problems.append(f"rising edge at {rises[i]}: position {b} outside 0..5")
                return msgs, problems
            pair.append(b)
            prev, a, i = rises[i], b, i + 1
            if len(pair) == 2:
                code = 6 * pair[0] + pair[1]
                pair = []
                if code == END:
                    ended = True
                    break
                if code > 31:
                    problems.append(f"reserved pair code {code} at {prev}")
                    return msgs, problems
                syms.append(code)
        if not ended:
            problems.append(f"message from {lead} cut off (no END)")
            return msgs, problems
        if not 2 <= len(syms) <= MAX_SYMS + 1:
            problems.append(f"message from {lead}: {len(syms)} symbols before END (2..26 allowed)")
            return msgs, problems
        data, chk = syms[:-1], syms[-1]
        if crc5(data) != chk:
            problems.append(f"message from {lead}: check {chk} != computed {crc5(data)}")
            return msgs, problems
        msgs.append(data)
        last_end = prev
    return msgs, problems


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:   # noqa: BLE001
        return [], [f"decoder failure {e!r}"]
