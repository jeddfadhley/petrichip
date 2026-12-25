"""f17a: SEESAW. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

One wire. Every data cell is a LOW run followed by a HIGH run; the 2-bit
value of the cell is the class of the ratio HIGH/LOW (four log-spaced
classes). There is no calibration: every cell carries its own reference,
so the unit may differ from cell to cell anywhere in 1-4 us.
"""
import random   # noqa: F401

NAME = "SEESAW"
WIRES = ["LINE"]
IDLE = [0]
RATE_TOL = 0.05           # nominal; in fact any unit 1-4 us per cell is valid
CORNERS = ["nominal", "fast", "slow", "wander"]

# (low units, high units) of a data cell, by value
CELL = {0: (3, 1), 1: (4, 3), 2: (3, 4), 3: (1, 3)}
HEADER_UNITS = 2
U_NOM, U_MIN, U_MAX = 100, 50, 200        # samples (2 us, 1 us, 4 us)
RUN_MIN, RUN_MAX, GAP = 40, 999, 1000     # receiver limits, samples
SEED = 0xA5


def check_byte(data):
    c = SEED
    for b in data:
        c = (((c << 1) | (c >> 7)) & 0xFF) ^ b
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255] * 16, [0x1B]]
    while len(out) < n:
        k = rng.choice([1, 2, 3, 5, 8, 11, 15, 16, rng.randint(1, 16)])
        out.append([rng.choice([0, 255, rng.randrange(256)]) if rng.random() < 0.2
                    else rng.randrange(256) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def _symbols(data, chk=None, lsb_first=False):
    out = []
    for b in list(data) + [check_byte(data) if chk is None else chk]:
        s = [(b >> 6) & 3, (b >> 4) & 3, (b >> 2) & 3, b & 3]
        out += s[::-1] if lsb_first else s
    return out


def _render(edges, total, idle=0):
    out, cur, pos = [], idle, 0
    for t in edges:
        out.extend([cur] * (t - pos))
        pos, cur = t, cur ^ 1
    out.extend([cur] * (total - pos))
    return out


def _encode(msgs, rng, corner=None, cells_fn=None, gap_fn=None, chk_fn=None,
            lsb_first=False, idle=0):
    t = 1010 + (rng.randrange(0, 400) if corner is None else 0)
    edges = []
    nedge = 0
    for mi, m in enumerate(msgs):
        syms = _symbols(m, None if chk_fn is None else chk_fn(m), lsb_first)
        base = rng.uniform(60, 180)

        def unit(i):
            if corner is None:
                return min(U_MAX, max(U_MIN, base * rng.uniform(0.9, 1.1)))
            if corner == "nominal":
                return U_NOM
            if corner == "fast":
                return U_MIN
            if corner == "slow":
                return U_MAX
            return U_MIN if i % 2 == 0 else U_MAX          # wander

        cells = [CELL[v] for v in syms] if cells_fn is None else cells_fn(syms)
        x = float(t)
        ideal = [x]
        x += HEADER_UNITS * unit(-1)
        ideal.append(x)
        for i, (lo, hi) in enumerate(cells):
            u = unit(i)
            x += lo * u
            ideal.append(x)
            x += hi * u
            ideal.append(x)
        for e in ideal:
            if corner is None:
                j = rng.uniform(-2, 2)
            elif corner == "nominal":
                j = 0
            else:
                j = 2 if (nedge % 2 == 0) == (corner != "slow") else -2
            nedge += 1
            edges.append(int(round(e + j)))
        if gap_fn is not None:
            gap = gap_fn(rng)
        elif corner is None:
            gap = rng.randrange(1300, 3000)
        elif corner == "slow":
            gap = 5000
        elif corner == "nominal":
            gap = 2500
        else:
            gap = 1250
        t = edges[-1] + gap
    total = edges[-1] + 1000 + (rng.randrange(0, 300) if corner is None else 0)
    return _render(edges, total, idle)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


def _broken_lsb_first(msgs, rng):
    """Sends the four symbols of every byte least significant pair first."""
    return _encode(msgs, rng, lsb_first=True)


def _broken_no_seed(msgs, rng):
    """Check computed with seed 0 instead of 0xA5."""
    def chk(m):
        c = 0
        for b in m:
            c = (((c << 1) | (c >> 7)) & 0xFF) ^ b
        return c
    return _encode(msgs, rng, chk_fn=chk)


def _broken_half_duty(msgs, rng):
    """Values 1 and 2 sent as equal LOW and HIGH (3.5 + 3.5 units)."""
    def cells(syms):
        return [(3.5, 3.5) if v in (1, 2) else CELL[v] for v in syms]
    return _encode(msgs, rng, cells_fn=cells)


def _broken_short_gap(msgs, rng):
    """Gap between messages only 12 us (600 samples)."""
    return _encode(msgs, rng, gap_fn=lambda r: 600)


def _broken_linear_ratios(msgs, rng):
    """Ratios spaced linearly by duty cycle (HIGH = 1,2,3,4 of 5 units)."""
    def cells(syms):
        return [(5 - (v + 1), v + 1) for v in syms]
    return _encode(msgs, rng, cells_fn=cells)


BROKEN = {"lsb_first": _broken_lsb_first, "no_seed": _broken_no_seed,
          "half_duty": _broken_half_duty, "short_gap": _broken_short_gap,
          "linear_ratios": _broken_linear_ratios}


def classify(lo, hi):
    if 15 * hi >= 4 * lo and 12 * hi <= 5 * lo:
        return 0
    if 5 * hi >= 3 * lo and 16 * hi <= 15 * lo:
        return 1
    if 15 * hi >= 16 * lo and 3 * hi <= 5 * lo:
        return 2
    if 5 * hi >= 12 * lo and 4 * hi <= 15 * lo:
        return 3
    return None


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


def decode(samples):
    msgs, problems = [], []
    if not samples:
        return msgs, problems
    rs = _runs(samples)
    if rs[0][0] != 0:
        return msgs, ["capture does not begin idle (LINE high at sample 0)"]
    pos = rs[0][1]
    i = 1
    N = len(rs)
    while i < N:
        # rs[i] is a HIGH run: the header
        hdr = rs[i][1]
        start = pos
        if i == N - 1:
            problems.append(f"message at {start}: cut off (capture ends in header)")
            break
        bad = []
        if not RUN_MIN <= hdr <= RUN_MAX:
            bad.append(f"header HIGH {hdr} samples outside {RUN_MIN}-{RUN_MAX}")
        pos += hdr
        i += 1
        syms = []
        cut = False
        while True:
            lo = rs[i][1]
            if lo >= GAP:
                pos += lo
                i += 1
                break
            if i == N - 1:
                cut = True
                break
            hi = rs[i + 1][1]
            if i + 1 == N - 1:
                cut = True
                break
            if lo < RUN_MIN:
                bad.append(f"LOW run {lo} at {pos} shorter than {RUN_MIN}")
            if not RUN_MIN <= hi <= RUN_MAX:
                bad.append(f"HIGH run {hi} at {pos + lo} outside {RUN_MIN}-{RUN_MAX}")
            v = classify(lo, hi)
            if v is None:
                bad.append(f"cell at {pos}: LOW {lo}, HIGH {hi}: ratio in no class")
                v = 0
            syms.append(v)
            pos += lo + hi
            i += 2
        if cut:
            problems.append(f"message at {start}: cut off by the end of the capture")
            break
        c = len(syms)
        if c % 4 or not 8 <= c <= 68:
            bad.append(f"{c} cells (must be a multiple of 4, 8-68)")
        else:
            by = [syms[k] << 6 | syms[k + 1] << 4 | syms[k + 2] << 2 | syms[k + 3]
                  for k in range(0, c, 4)]
            data, chk = by[:-1], by[-1]
            if check_byte(data) != chk:
                bad.append(f"check {chk:#04x}, computed {check_byte(data):#04x}")
            elif not bad:
                msgs.append(data)
        problems += [f"message at {start}: {b}" for b in bad]
    return msgs, problems
