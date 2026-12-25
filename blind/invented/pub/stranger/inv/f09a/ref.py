"""f09a: NINEPAIR. The inventor's reference: messages, encoder, broken
encoders, strict decoder (see SPEC.md).

One wire, idle 0. Every run is one of three lengths S/M/L (2, 3, 4 units of
500 ns). Two consecutive runs form a pair: 9 combinations, 8 carry a 3-bit
group, the 9th (L,L) is the start marker. A frame ends with one closing run
whose length gives the number of pad bits. Check: Fletcher mod 8 over the
groups and the pad count.
"""
import random   # noqa: F401

NAME = "NINEPAIR"
WIRES = ["DATA"]
IDLE = [0]
RATE_TOL = 0.05
CORNERS = ["nominal", "fast", "slow", "fast_jitter", "slow_jitter"]

NOM = (50, 75, 100)                 # S, M, L in samples
WIN = ((38, 62), (63, 87), (88, 112))
GAP_MIN = 500                       # receiver: idle run >= this ends a frame
GAP_NOM = 1500                      # sender nominal gap (>= 1000)
MAX_GROUPS = 40
JIT = 2


# ------------------------------------------------------------ messages
def messages(rng):
    lens = [1, 120, 2, 3, 4] + [rng.randint(1, 120) for _ in range(rng.randint(5, 9))]
    out = []
    for i, n in enumerate(lens):
        if i == 0:
            b = "1"
        elif i == 1:
            b = "1" * 120
        elif i == 2:
            b = "00"
        else:
            b = "".join(rng.choice("01") for _ in range(n))
        out.append({"bits": b})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return len(msg["bits"])


# ------------------------------------------------------------ encoder
def fletcher(values):
    a, b = 1, 0
    for v in values:
        a = (a + v) % 8
        b = (b + a) % 8
    return a, b


def frame_classes(bits, pad_front=False, skip_pad_in_check=False):
    """Run classes (0=S,1=M,2=L) of one frame."""
    p = (-len(bits)) % 3
    padded = ("0" * p + bits) if pad_front else (bits + "0" * p)
    groups = [int(padded[i:i + 3], 2) for i in range(0, len(padded), 3)]
    c1, c2 = fletcher(groups if skip_pad_in_check else groups + [p])
    cls = [2, 2]
    for v in groups + [c1, c2]:
        cls += [v // 3, v % 3]
    cls.append(p)
    return cls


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
    """durations: nominal runs from the first edge on (alternating levels,
    starting with first_level). Returns samples with lead/tail idle."""
    edges = [lead]
    cum = 0.0
    for k, d in enumerate(durations):
        cum += d
        edges.append(lead + int(round(f * cum)) + jit(k + 1))
    out = [idle_level] * lead
    lvl = first_level
    for k in range(len(durations)):
        n = edges[k + 1] - edges[k]
        out.extend([lvl] * n)
        lvl ^= 1
    out.extend([idle_level] * 1200)
    return out


def _encode(msgs, rng, corner=None, f_override=None, gap_override=None, **kw):
    f, jit, gap, lead = _params(rng, corner)
    if f_override is not None:
        f = f_override
    durs = []
    for i, m in enumerate(msgs):
        cls = frame_classes(m["bits"], **kw)
        durs += [NOM[c] for c in cls]
        if i < len(msgs) - 1:
            durs.append(gap_override if gap_override is not None else gap())
    return render(durs, f, jit, lead, 1, 0)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


# ------------------------------------------------------------ broken
def _broken_check_without_pad(msgs, rng):
    """Sender leaves the pad count out of the Fletcher check."""
    return _encode(msgs, rng, None, skip_pad_in_check=True)


def _broken_slow_clock(msgs, rng):
    """Sender's unit is 15 % long (wrong oscillator)."""
    return _encode(msgs, rng, None, f_override=1.15)


def _broken_pad_front(msgs, rng):
    """Sender puts the pad zeros in front of the bits instead of after."""
    return _encode(msgs, rng, None, pad_front=True)


def _broken_short_gap(msgs, rng):
    """Sender leaves only 6 us between frames."""
    return _encode(msgs, rng, None, gap_override=300)


BROKEN = {"check_without_pad": _broken_check_without_pad,
          "slow_clock": _broken_slow_clock,
          "pad_front": _broken_pad_front,
          "short_gap": _broken_short_gap}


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
    """rs: run lengths of one frame (first is level 1). (msg, problems)."""
    K = len(rs)
    cls = []
    for i, n in enumerate(rs):
        c = _cls(n)
        if c is None:
            return None, [f"{where}: run {i} of {n} samples outside every window"]
        cls.append(c)
    if K % 2 == 0 or K < 9:
        return None, [f"{where}: {K} runs (must be odd and >= 9)"]
    pairs = [3 * cls[2 * i] + cls[2 * i + 1] for i in range((K - 1) // 2)]
    if pairs[0] != 8:
        return None, [f"{where}: no start marker"]
    if 8 in pairs[1:]:
        return None, [f"{where}: marker inside the frame"]
    g = len(pairs) - 3
    if g > MAX_GROUPS:
        return None, [f"{where}: {g} groups (> {MAX_GROUPS})"]
    groups = pairs[1:1 + g]
    p = cls[-1]
    if fletcher(groups + [p]) != (pairs[-2], pairs[-1]):
        return None, [f"{where}: check fails"]
    bits = "".join(format(v, "03b") for v in groups)
    if p and bits[-p:] != "0" * p:
        return None, [f"{where}: pad bits not zero"]
    return {"bits": bits[:len(bits) - p]}, []


def decode(samples):
    msgs, problems = [], []
    rs = _runs(samples)
    if not rs:
        return [], []
    if rs[0][0] != 0:
        return [], ["capture does not start idle (0)"]
    i = 1
    nf = 0
    while i < len(rs):
        # rs[i] is a level-1 run: a frame starts
        j = i
        frame = []
        while j < len(rs):
            lvl, n = rs[j]
            if lvl == 0 and (n >= GAP_MIN or j == len(rs) - 1):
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
