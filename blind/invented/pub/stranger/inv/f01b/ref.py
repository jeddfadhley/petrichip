"""f01b: TWO-OF-FOUR. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

One wire, idle high. Runs are Short (2 units) or Long (3 units), unit
T = 20 samples. Runs are read in groups of four (low, high, low, high); each
group holds exactly two Long runs (a constant-weight permutation). Four of the
six patterns carry 2 bits; LLSS starts a frame; SSL followed by the idle gap
ends it.
"""
import random   # noqa: F401

NAME = "TWO-OF-FOUR"
WIRES = ["LINE"]
IDLE = [1]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow"]

T = 20
JIT = 2.0
S_WIN = (33, 47)
L_WIN = (53, 67)
GAP_MIN = 160
GAP_NOM = (200, 600)

SYM = {0: "LSSL", 1: "LSLS", 2: "SLSL", 3: "SLLS"}
START = "LLSS"
END3 = "SSL"
PAT = {v: k for k, v in SYM.items()}


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [65535] * 8, [rng.randrange(65536) for _ in range(8)]]
    while len(out) < n:
        k = rng.randint(1, 8)
        out.append([rng.randrange(65536) for _ in range(k)])
    out = out[:n]
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 16 * len(msg)


def crc16(data, init=0xFFFF):
    c = init
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def to_bytes(words):
    out = []
    for w in words:
        out += [w >> 8, w & 0xFF]
    return out


def frame_runs(msg, crc_fn=None, sym=SYM, start=START, end=True):
    words = list(msg) + [(crc_fn or (lambda m: crc16(to_bytes(m))))(msg)]
    s = start
    for w in words:
        for i in range(8):
            s += sym[(w >> (14 - 2 * i)) & 3]
    if end:
        s += END3
    return [2 if c == "S" else 3 for c in s]


def render(frames, rng, corner, gap_fn=None, rate=None):
    """frames: lists of run lengths in units, first run low; after each frame
    the wire is high (idle) for the gap."""
    if rate is None:
        rate = {None: None, "fast": 1 - RATE_TOL, "slow": 1 + RATE_TOL, "nominal": 1.0}[corner]
        if rate is None:
            rate = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    edges = []
    t = 1000.0 + (rng.uniform(0, 200) if corner is None else 100)
    for fi, units in enumerate(frames):
        for u in units:
            edges.append(t)
            t += u * T * rate
        if len(units) % 2:        # frame ends low: one edge back to idle high
            edges.append(t)
        if gap_fn is not None:
            g = gap_fn(fi)
        elif corner is None:
            g = rng.uniform(*GAP_NOM)
        else:
            g = {"fast": GAP_NOM[0], "slow": GAP_NOM[1], "nominal": 300}[corner]
        t += g * rate
    end = t + 1200
    pos = []
    for i, te in enumerate(edges):
        if corner == "nominal":
            j = 0.0
        elif corner is None:
            j = rng.uniform(-JIT, JIT)
        else:
            j = JIT if i % 2 == 0 else -JIT
            if corner == "fast":
                j = -j
        pos.append(int(round(te + j)))
    n = int(round(end))
    out = [1] * n
    level = 1
    last = 0
    for p in pos + [n]:
        if not level:
            for i in range(last, p):
                out[i] = 0
        last = p
        level ^= 1
    return out


def encode(msgs, rng, corner=None):
    return render([frame_runs(m) for m in msgs], rng, corner)


# ---------------------------------------------------------------- broken senders
def _crc_little_endian(msgs, rng):
    """Words fed to the CRC low byte first."""
    def f(m):
        b = []
        for w in m:
            b += [w & 0xFF, w >> 8]
        return crc16(b)
    return render([frame_runs(m, crc_fn=f) for m in msgs], rng, None)


def _no_start(msgs, rng):
    """Sender omits the start group."""
    return render([frame_runs(m, start="") for m in msgs], rng, None)


def _fixed_fourth(msgs, rng):
    """Sender always makes the fourth run of a group Short."""
    sym = {k: v[:3] + "S" for k, v in SYM.items()}
    return render([frame_runs(m, sym=sym) for m in msgs], rng, None)


def _fast_clock(msgs, rng):
    """Sender's clock 14 % fast: Short runs fall below their window."""
    return render([frame_runs(m) for m in msgs], rng, None, rate=0.86)


def _short_gap(msgs, rng):
    """Gap of 6 units (120 samples) between frames."""
    return render([frame_runs(m) for m in msgs], rng, None, gap_fn=lambda i: 120)


BROKEN = {"crc_little_endian": _crc_little_endian, "no_start": _no_start,
          "fixed_fourth": _fixed_fourth, "fast_clock": _fast_clock, "short_gap": _short_gap}


# ---------------------------------------------------------------- decoder
def _runs(samples):
    out = []
    prev = None
    n = 0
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


def _cls(n):
    if S_WIN[0] <= n <= S_WIN[1]:
        return "S"
    if L_WIN[0] <= n <= L_WIN[1]:
        return "L"
    return None


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:     # noqa: BLE001
        return [], [f"internal error {e!r}"]


def _decode(samples):
    msgs = []
    rs = _runs(samples)
    if not rs:
        return [], []
    if rs[0][0] != 1:
        return [], ["capture does not begin at the idle level (high)"]
    if rs[-1][0] != 1:
        return [], ["capture does not end at the idle level (high): message cut off"]
    i = 1
    pos = rs[0][1]
    while i < len(rs):
        # idle: a frame begins with a group; the first must be the start group
        syms = []
        first = True
        while True:
            if i + 3 >= len(rs):
                return msgs, [f"sample {pos}: message cut off at the end of the capture"]
            g = rs[i:i + 4]
            c = [_cls(n) for _, n in g[:3]]
            if None in c:
                return msgs, [f"sample {pos}: run outside the Short and Long windows"]
            p3 = "".join(c)
            if p3 == END3 and not first:
                if g[3][1] < GAP_MIN:
                    return msgs, [f"sample {pos}: end group not followed by a gap of {GAP_MIN} samples"]
                i += 4
                pos += sum(n for _, n in g)
                break
            c4 = _cls(g[3][1])
            if c4 is None:
                return msgs, [f"sample {pos}: run outside the Short and Long windows"]
            p = p3 + c4
            if first:
                if p != START:
                    return msgs, [f"sample {pos}: frame does not begin with the start group"]
                first = False
            elif p in PAT:
                syms.append(PAT[p])
            else:
                return msgs, [f"sample {pos}: illegal group {p}"]
            i += 4
            pos += sum(n for _, n in g)
        if len(syms) % 8 or not 16 <= len(syms) <= 72:
            return msgs, [f"sample {pos}: frame of {len(syms)} groups (need 16..72, multiple of 8)"]
        words = []
        for k in range(0, len(syms), 8):
            w = 0
            for s in syms[k:k + 8]:
                w = w << 2 | s
            words.append(w)
        if crc16(to_bytes(words[:-1])) != words[-1]:
            return msgs, [f"sample {pos}: CRC-16 check fails"]
        msgs.append(words[:-1])
    return msgs, []
