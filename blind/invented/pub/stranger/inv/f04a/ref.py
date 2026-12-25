"""f04a: QUARUN. One wire; every run (high or low) carries a 2-bit symbol in
its length (1-4 units); the frame flag is two consecutive 4-unit runs, kept
out of the data by a 1-unit stuff run inserted after every 4-unit data run.
See SPEC.md.
"""
import random   # noqa: F401

NAME = "QUARUN"
WIRES = ["DATA"]
IDLE = [0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "slow_jitter"]

U = 50                      # samples per unit (1 us)
WIN = {1: (43, 57), 2: (91, 109), 3: (139, 161), 4: (187, 213)}
IDLE_MIN = 600              # samples: shortest low run that counts as idle
GAP_NOM = 2000              # sender's nominal gap between frames
LEAD = 1500                 # idle before the first and after the last frame
MAX_BYTES = 17              # 16 payload + 1 check


def crc8(data):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x2F) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0xFF] * 16, [0x00], [rng.randrange(256)]]
    while len(out) < n:
        k = rng.randint(1, 16)
        out.append([rng.choice((0, 255, rng.randrange(256))) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def frame_units(msg, stuff=True, tail=True, crcf=crc8):
    """Run lengths in units for one frame (first run high)."""
    data = list(msg) + [crcf(msg)]
    u = [4, 4]
    for b in data:
        for sh in (6, 4, 2, 0):
            s = b >> sh & 3
            u.append(s + 1)
            if s == 3 and stuff:
                u.append(1)
    u += [4, 4]
    if tail and len(u) % 2 == 0:      # last flag run was low: 1-unit high tail
        u.append(1)
    return u


def _render(frames, rng, f, jit, gaps, unit=U):
    """frames: list of unit lists. f: rate factor. jit(): per-edge jitter."""
    t = LEAD
    edges = []
    for k, units in enumerate(frames):
        if k:
            t += gaps[k - 1]
        for x in units:
            edges.append(t)
            t += x * unit
        edges.append(t)                 # the edge back to idle
    out_edges = [int(round(e * f)) + jit() for e in edges]
    end = out_edges[-1] + LEAD
    s, lvl, p = [], 0, 0
    for e in out_edges:
        s.extend([lvl] * (e - p))
        lvl ^= 1
        p = e
    s.extend([lvl] * (end - p))
    return s


def _timing(rng, corner, n):
    if corner == "nominal":
        return 1.0, (lambda: 0), [GAP_NOM] * n
    if corner == "fast":
        return 1 - RATE_TOL, (lambda: 0), [GAP_NOM] * n
    if corner == "slow":
        return 1 + RATE_TOL, (lambda: 0), [GAP_NOM] * n
    if corner == "slow_jitter":
        st = [0]

        def j():
            st[0] ^= 1
            return 2 if st[0] else -2
        return 1 + RATE_TOL, j, [GAP_NOM] * n
    f = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    return f, (lambda: rng.randint(-2, 2)), [rng.randint(GAP_NOM, 3 * GAP_NOM) for _ in range(n)]


def encode(msgs, rng, corner=None, **kw):
    f, j, gaps = _timing(rng, corner, len(msgs))
    unit = kw.pop("unit", U)
    return _render([frame_units(m, **kw) for m in msgs], rng, f, j, gaps, unit)


def _b_no_stuff(msgs, rng):
    return encode(msgs, rng, None, stuff=False)


def _b_bad_crc(msgs, rng):
    def wrong(m):          # CRC started from 0xFF instead of 0x00
        c = 0xFF
        for b in m:
            c ^= b
            for _ in range(8):
                c = ((c << 1) ^ 0x2F) & 0xFF if c & 0x80 else (c << 1) & 0xFF
        return c
    return encode(msgs, rng, None, crcf=wrong)


def _b_slow_unit(msgs, rng):
    return encode(msgs, rng, "nominal", unit=55)       # 10 % slow clock


def _b_no_tail(msgs, rng):
    return encode(msgs, rng, None, tail=False)


BROKEN = {"no_stuff_run": _b_no_stuff, "crc_init_ff": _b_bad_crc,
          "clock_10pct_slow": _b_slow_unit, "no_tail_pulse": _b_no_tail}


def _cls(n):
    for k, (lo, hi) in WIN.items():
        if lo <= n <= hi:
            return k
    return 0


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


class _Err(Exception):
    pass


def _frame(rs, i, last):
    """Parse a frame whose first (high) run is rs[i]. Returns (bytes, j) with
    j the index of the idle run after it."""
    def get(j):
        if j >= last:
            raise _Err(f"run {j}: capture ends inside a message")
        return rs[j]

    for j in (i, i + 1):
        lv, n = get(j)
        if _cls(n) != 4:
            raise _Err(f"run {j}: opening flag run of {n} samples is not a 4-unit run")
    j = i + 2
    syms = []
    while True:
        lv, n = get(j)
        c = _cls(n)
        if c == 0:
            raise _Err(f"run {j}: {n} samples is outside every run window")
        if c < 4:
            syms.append(c - 1)
            j += 1
            continue
        lv2, n2 = get(j + 1)
        c2 = _cls(n2)
        if c2 == 1:
            syms.append(3)
            j += 2
        elif c2 == 4:
            j += 2
            break
        else:
            raise _Err(f"run {j + 1}: {n2} samples after a 4-unit data run (stuff run missing)")
        if len(syms) > 4 * MAX_BYTES:
            raise _Err(f"run {j}: frame longer than {MAX_BYTES} bytes")
    if rs[j - 1][0] == 0:               # flag ended low: 1-unit high tail
        lv, n = get(j)
        if _cls(n) != 1:
            raise _Err(f"run {j}: tail run of {n} samples is not a 1-unit run")
        j += 1
    if j < last and rs[j][1] < IDLE_MIN:
        raise _Err(f"run {j}: idle after a frame only {rs[j][1]} samples (< {IDLE_MIN})")
    if len(syms) % 4:
        raise _Err(f"run {j}: {len(syms)} symbols, not a whole number of bytes")
    data = [(syms[k] << 6) | (syms[k + 1] << 4) | (syms[k + 2] << 2) | syms[k + 3]
            for k in range(0, len(syms), 4)]
    if not 2 <= len(data) <= MAX_BYTES:
        raise _Err(f"run {j}: frame has {len(data)} bytes (2-{MAX_BYTES} allowed)")
    if crc8(data[:-1]) != data[-1]:
        raise _Err(f"run {j}: check byte {data[-1]:#04x}, computed {crc8(data[:-1]):#04x}")
    return data[:-1], j


def decode(samples):
    msgs, probs = [], []
    try:
        rs = _runs(samples)
        if not rs:
            return [], []
        last = len(rs) - 1
        if rs[0][0] != 0:
            probs.append("capture does not start idle (low)")
            return msgs, probs
        if rs[last][0] != 0:
            probs.append("capture ends with the wire high (inside a message)")
        i = 1
        while i <= last:
            if rs[i][0] == 0:          # can only happen after a resync
                i += 1
                continue
            if i == last:
                break
            try:
                data, j = _frame(rs, i, last)
                msgs.append(data)
                i = j + 1
            except _Err as e:
                probs.append(str(e))
                k = i + 1               # resync: next idle-length low run
                while k <= last and not (rs[k][0] == 0 and (rs[k][1] >= IDLE_MIN or k == last)):
                    k += 1
                i = k + 1
    except Exception as e:  # noqa: BLE001
        probs.append(f"internal: {e!r}")
    return msgs, probs
