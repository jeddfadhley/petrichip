"""f09b: TRIWALK. The inventor's reference: messages, encoder, broken
encoders, strict decoder (see SPEC.md).

One wire, idle 1. After a 4 us start run (low), every run has one of three
length classes (0.8 / 1.2 / 1.6 us). A bit is the cyclic step between the
class of a run and the class of the run before it: +1 = bit 0, +2 = bit 1.
A step of 0 (a run repeating the previous class) is the end mark. Fields:
node (7 bits), count (4), count data bytes, CRC-8 over all bits.
"""
import random   # noqa: F401

NAME = "TRIWALK"
WIRES = ["LINE"]
IDLE = [1]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "fast_jitter", "slow_jitter"]

NOM = (40, 60, 80)                  # class 0, 1, 2 in samples
WIN = ((30, 49), (50, 69), (70, 89))
START_NOM = 200
START_WIN = (170, 230)
GAP_MIN = 500
GAP_NOM = 1500
JIT = 2
CRC_POLY, CRC_INIT = 0x31, 0x5A


# ------------------------------------------------------------ messages
def messages(rng):
    out = [{"node": 0, "data": []},
           {"node": 127, "data": [255] * 14},
           {"node": 85, "data": [0, 255, 0x5A]}]
    for _ in range(rng.randint(5, 11)):
        out.append({"node": rng.randint(0, 127),
                    "data": [rng.randint(0, 255) for _ in range(rng.randint(0, 14))]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 7 + 8 * len(msg["data"])


# ------------------------------------------------------------ encoder
def crc8(bits, init=CRC_INIT):
    reg = init
    for b in bits:
        top = (reg >> 7) ^ b
        reg = (reg << 1) & 0xFF
        if top:
            reg ^= CRC_POLY
    return reg


def _bits(v, n, lsb_first=False):
    b = [(v >> (n - 1 - i)) & 1 for i in range(n)]
    return b[::-1] if lsb_first else b


def frame_bits(msg, lsb_first=False, crc_init=CRC_INIT):
    bits = _bits(msg["node"], 7) + _bits(len(msg["data"]), 4)
    for d in msg["data"]:
        bits += _bits(d, 8, lsb_first)
    return bits + _bits(crc8(bits, crc_init), 8)


def frame_runs(msg, end_mark=True, start=START_NOM, **kw):
    runs = [start]
    c = 0
    for b in frame_bits(msg, **kw):
        c = (c + 1 + b) % 3
        runs.append(NOM[c])
    if end_mark:
        runs.append(NOM[c])
    return runs


def _params(rng, corner):
    if corner == "nominal":
        return 1.0, (lambda k: 0), (lambda: GAP_NOM), 1200
    if corner in ("fast", "slow", "fast_jitter", "slow_jitter"):
        f = 1 - RATE_TOL if corner.startswith("fast") else 1 + RATE_TOL
        if corner.endswith("jitter"):
            j = (lambda k: JIT if k % 2 else -JIT) if corner.startswith("fast") else \
                (lambda k: -JIT if k % 2 else JIT)
        else:
            j = (lambda k: 0)
        return f, j, (lambda: 1000), 1000 + (0 if corner.startswith("fast") else 300)
    f = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    return f, (lambda k: rng.randint(-JIT, JIT)), (lambda: rng.randint(1000, 3000)), rng.randint(1000, 1600)


def render(durations, f, jit, lead, first_level, idle_level):
    edges = [lead]
    cum = 0.0
    for k, d in enumerate(durations):
        cum += d
        edges.append(lead + int(round(f * cum)) + jit(k + 1))
    out = [idle_level] * lead
    lvl = first_level
    for k in range(len(durations)):
        out.extend([lvl] * (edges[k + 1] - edges[k]))
        lvl ^= 1
    out.extend([idle_level] * 1200)
    return out


def _encode(msgs, rng, corner=None, **kw):
    f, jit, gap, lead = _params(rng, corner)
    durs = []
    for i, m in enumerate(msgs):
        durs += frame_runs(m, **kw)
        if i < len(msgs) - 1:
            durs.append(gap())
    return render(durs, f, jit, lead, 0, 1)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


# ------------------------------------------------------------ broken
def _broken_no_end_mark(msgs, rng):
    """Sender goes idle right after the last CRC bit (no end mark)."""
    return _encode(msgs, rng, None, end_mark=False)


def _broken_crc_init_zero(msgs, rng):
    """Sender starts the CRC register at 0 instead of 0x5A."""
    return _encode(msgs, rng, None, crc_init=0)


def _broken_lsb_first(msgs, rng):
    """Sender sends data bytes LSB first (CRC over what it sends)."""
    return _encode(msgs, rng, None, lsb_first=True)


def _broken_short_start(msgs, rng):
    """Sender's start run is 2.4 us instead of 4 us."""
    return _encode(msgs, rng, None, start=120)


BROKEN = {"no_end_mark": _broken_no_end_mark,
          "crc_init_zero": _broken_crc_init_zero,
          "lsb_first": _broken_lsb_first,
          "short_start": _broken_short_start}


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


def _cls(n):
    for c, (lo, hi) in enumerate(WIN):
        if lo <= n <= hi:
            return c
    return None


def _frame(rs, where):
    """rs: run lengths of one frame (first is the low start run)."""
    if not START_WIN[0] <= rs[0] <= START_WIN[1]:
        return None, [f"{where}: start run of {rs[0]} samples outside {START_WIN}"]
    cls = [0]
    for i, n in enumerate(rs[1:], 1):
        c = _cls(n)
        if c is None:
            return None, [f"{where}: run {i} of {n} samples outside every window"]
        cls.append(c)
    bits = []
    for i in range(1, len(cls)):
        d = (cls[i] - cls[i - 1]) % 3
        if d == 0:
            if i != len(cls) - 1:
                return None, [f"{where}: end mark at run {i} is not the last run"]
            break
        bits.append(d - 1)
    else:
        return None, [f"{where}: no end mark"]
    n = len(bits)
    if n < 19 or (n - 19) % 8:
        return None, [f"{where}: {n} bits (must be 19 + 8k)"]
    cnt = int("".join(map(str, bits[7:11])), 2)
    if 19 + 8 * cnt != n:
        return None, [f"{where}: count {cnt} does not match {n} bits"]
    if cnt > 14:
        return None, [f"{where}: count {cnt} > 14"]
    if crc8(bits[:-8]) != int("".join(map(str, bits[-8:])), 2):
        return None, [f"{where}: CRC fails"]
    node = int("".join(map(str, bits[:7])), 2)
    data = [int("".join(map(str, bits[11 + 8 * i:19 + 8 * i])), 2) for i in range(cnt)]
    return {"node": node, "data": data}, []


def decode(samples):
    msgs, problems = [], []
    rs = _runs(samples)
    if not rs:
        return [], []
    if rs[0][0] != 1:
        return [], ["capture does not start idle (1)"]
    i = 1
    nf = 0
    while i < len(rs):
        j = i
        frame = []
        while j < len(rs):
            lvl, n = rs[j]
            if lvl == 1 and (n >= GAP_MIN or j == len(rs) - 1):
                break
            frame.append(n)
            j += 1
        if j == len(rs):
            problems.append(f"frame {nf}: cut off at the end of the capture")
            break
        m, p = _frame(frame, f"frame {nf}")
        if p:
            problems += p
        else:
            msgs.append(m)
        nf += 1
        i = j + 1
    return msgs, problems
