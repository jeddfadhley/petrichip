"""f15a: TURNSTILE. One wire. Every data edge carries 2 bits: its direction
(rise = 1) and the interval before it (2 units = 0, 3 units = 1). A short
"turn" edge (1 unit) lets the next data edge repeat the previous direction.
See SPEC.md.
"""
import random   # noqa: F401

NAME = "TURNSTILE"
WIRES = ["LINE"]
IDLE = [0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow"]

U = 50                       # one unit = 1 us = 50 samples
T_NOM, A_NOM, B_NOM = 50, 100, 150
WIN_T = (42, 58)
WIN_A = (90, 110)
WIN_B = (138, 162)
GAP_MIN = 400                # an interval >= this ends a message
GAP_NOM = 800                # sender's nominal gap (at least)
LEAD = 1100
JIT = 2


def check_byte(data):
    c = 0x5A
    for b in data:
        c = ((c << 1) | (c >> 7)) & 0xFF
        c ^= b
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[rng.choice((0, 255))], [rng.randrange(256) for _ in range(15)],
           [0] * rng.randint(1, 15), [255] * rng.randint(1, 15)]
    while len(out) < n:
        out.append([rng.randrange(256) for _ in range(rng.randint(1, 15))])
    out = out[:n]
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def symbols_of(data, check=None):
    """2-bit symbols, MSB first, of data + check byte."""
    bs = list(data) + [check_byte(data) if check is None else check]
    out = []
    for b in bs:
        for sh in (6, 4, 2, 0):
            out.append(b >> sh & 3)
    return out


def frame_intervals(syms, close=True):
    """Nominal intervals (samples) between successive edges of one message,
    after the start edge (which rises from low)."""
    iv = []
    level = 1                 # after the start edge
    for s in syms:
        want = s >> 1         # direction: 1 = rise (line becomes 1)
        if level == want:     # repeating the direction: turn edge first
            iv.append(T_NOM)
            level ^= 1
        iv.append(B_NOM if s & 1 else A_NOM)
        level ^= 1
    if level == 1 and close:
        iv.append(T_NOM)      # closing edge
    return iv


def _render(frames, rng, corner, rate=None, jit=None, gap=None):
    """frames: list of interval lists. Returns samples."""
    if rate is None:
        rate = {"nominal": 1.0, "fast": 1 - RATE_TOL, "slow": 1 + RATE_TOL}.get(
            corner, None)
        if rate is None:
            rate = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    times = []                # nominal cumulative edge times
    t = 0.0
    for fi, iv in enumerate(frames):
        if fi:
            g = GAP_NOM if corner is not None else GAP_NOM + rng.randint(0, 400)
            if gap is not None:
                g = gap
            t += g
        times.append(t)
        for d in iv:
            t += d
            times.append(t)
    edges = []
    for k, tn in enumerate(times):
        if corner == "nominal":
            j = 0
        elif corner in ("fast", "slow"):
            j = JIT if k % 2 == 0 else -JIT
        else:
            j = rng.randint(-JIT, JIT)
        if jit is not None:
            j = jit(k)
        edges.append(LEAD + int(round(tn * rate)) + j)
    end = edges[-1] + 1200 if edges else 2000
    out = []
    level, prev = 0, 0
    for e in edges:
        out.extend([level] * (e - prev))
        prev = e
        level ^= 1
    out.extend([level] * (end - prev))
    return out


def encode(msgs, rng, corner=None):
    return _render([frame_intervals(symbols_of(m)) for m in msgs], rng, corner)


def _broken_check(msgs, rng):
    """Check byte computed with seed 0 instead of 0x5A."""
    fr = []
    for m in msgs:
        c = 0
        for b in m:
            c = (((c << 1) | (c >> 7)) & 0xFF) ^ b
        fr.append(frame_intervals(symbols_of(m, c)))
    return _render(fr, rng, None)


def _broken_slow_clock(msgs, rng):
    """Sender's clock 9 % slow: every duration too long."""
    return _render([frame_intervals(symbols_of(m)) for m in msgs], rng, None, rate=1.09)


def _broken_no_close(msgs, rng):
    """Sender forgets the closing edge: line left high after the message."""
    fr = [frame_intervals(symbols_of(m), close=False) for m in msgs]
    s = _render(fr, rng, None)
    if s[-1] != 0:            # make the capture end idle as the envelope wants
        s.extend([1] * 600 + [0] * 1200)
    return s


def _broken_lsb_first(msgs, rng):
    """Symbols sent least significant pair first."""
    fr = []
    for m in msgs:
        syms = symbols_of(m)
        rs = []
        for i in range(0, len(syms), 4):
            rs.extend(reversed(syms[i:i + 4]))
        fr.append(frame_intervals(rs))
    return _render(fr, rng, None)


BROKEN = {"bad_check": _broken_check, "slow_clock": _broken_slow_clock,
          "no_closing_edge": _broken_no_close, "lsb_first": _broken_lsb_first}


def _cls(d):
    if WIN_T[0] <= d <= WIN_T[1]:
        return "T"
    if WIN_A[0] <= d <= WIN_A[1]:
        return "A"
    if WIN_B[0] <= d <= WIN_B[1]:
        return "B"
    return None


def decode(samples):
    msgs, probs = [], []
    n = len(samples)
    if n == 0:
        return [], []
    prev = samples[0] & 1
    if prev != 0:
        return [], ["capture does not start low (idle)"]
    edges = []                # (time, new level)
    for i in range(1, n):
        b = samples[i] & 1
        if b != prev:
            edges.append((i, b))
            prev = b
    if not edges:
        return [], []
    if n - edges[-1][0] < GAP_MIN:
        probs.append("message cut off: capture ends less than 400 samples after the last edge")
    segs, cur = [], [edges[0]]
    for e in edges[1:]:
        if e[0] - cur[-1][0] >= GAP_MIN:
            segs.append(cur)
            cur = [e]
        else:
            cur.append(e)
    segs.append(cur)
    for si, seg in enumerate(segs):
        where = f"message {si} at sample {seg[0][0]}"
        if len(seg) % 2:
            probs.append(f"{where}: odd number of edges (line not low after it)")
            continue
        bad = None
        syms = []
        lastT = False
        for k in range(1, len(seg)):
            d = seg[k][0] - seg[k - 1][0]
            c = _cls(d)
            if c is None:
                bad = f"{where}: interval {d} samples before edge {k} outside every window"
                break
            if c == "T":
                if lastT:
                    bad = f"{where}: two turn intervals in a row at edge {k}"
                    break
                lastT = True
                continue
            lastT = False
            syms.append(seg[k][1] << 1 | (1 if c == "B" else 0))
        if bad:
            probs.append(bad)
            continue
        if len(syms) % 4 or not 8 <= len(syms) <= 64:
            probs.append(f"{where}: {len(syms)} data edges (must be a multiple of 4, 8 to 64)")
            continue
        bs = [syms[i] << 6 | syms[i + 1] << 4 | syms[i + 2] << 2 | syms[i + 3]
              for i in range(0, len(syms), 4)]
        data, chk = bs[:-1], bs[-1]
        if check_byte(data) != chk:
            probs.append(f"{where}: check byte {chk:#04x}, expected {check_byte(data):#04x}")
            continue
        msgs.append(data)
    return msgs, probs
