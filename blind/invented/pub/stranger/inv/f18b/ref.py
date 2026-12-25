"""f18b: Seesaw. The inventor's reference: messages, encoder, broken encoders,
strict decoder (see SPEC.md).

Two wires, both idle low. Octal digits are bursts of d+1 pulses; successive
bursts alternate between the two wires, so a burst ends where the other wire
takes over (no timing gap separates digits). Messages are separated by a
long silence on both wires; the digit string carries a mod-61 check.
"""
import random   # noqa: F401
from itertools import groupby

NAME = "Seesaw"
WIRES = ["EAST", "WEST"]
IDLE = [0, 0]
RATE_TOL = 0.05
CORNERS = ["nominal", "fast", "slow", "narrow", "wide"]

T_PULSE = 40      # 0.8 us high
T_SPACE = 40      # 0.8 us both low between pulses (same wire or hand-over)
T_MSG = 1000      # 20 us both low between messages (minimum nominal)
JIT = 2
LEAD, TRAIL = 1500, 2500

W_PULSE = (28, 60)
W_SPACE = (28, 60)
W_END = 600
MOD = 61


def check(digits):
    c = 0
    for d in digits:
        c = (c * 8 + d) % MOD
    return c


def digits_of(msg, order=None):
    ds = []
    for v in msg:
        ds += [v >> 9 & 7, v >> 6 & 7, v >> 3 & 7, v & 7]
    c = check(ds)
    return ds + (order(c) if order else [c // 8, c % 8])


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [4095] * 10]
    while len(out) < n:
        out.append([rng.choice((0, 4095, rng.randint(0, 4095))) for _ in range(rng.randint(1, 10))])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 12 * len(msg)


def _pulses(msgs, gaps, order=None, pulse=T_PULSE):
    """(wire, rise, fall) of every pulse, nominal samples."""
    out = []
    t = 0
    for mi, m in enumerate(msgs):
        if mi:
            t += gaps[mi]
        first = True
        for k, d in enumerate(digits_of(m, order)):
            for p in range(d + 1):
                if not first:
                    t += T_SPACE
                first = False
                out.append((k & 1, t, t + pulse))
                t += pulse
    return out


def _render(pulses, rate, jit, lead_overlap=0):
    edges = []
    prev_w = None
    for w, a, b in pulses:
        r = LEAD + int(round(a * rate)) + jit(True)
        if prev_w is not None and w != prev_w and lead_overlap:
            r -= lead_overlap
        edges.append((w, r, LEAD + int(round(b * rate)) + jit(False)))
        prev_w = w
    total = (edges[-1][2] if edges else LEAD) + TRAIL
    s = [0] * total
    for w, r, f in edges:
        bit = 1 << w
        for i in range(r, f):
            s[i] |= bit
    return s


def _encode(msgs, rng, corner=None, overlap=0, **kw):
    n = len(msgs)
    if corner is None:
        rate = rng.uniform(1 - RATE_TOL, 1 + RATE_TOL)
        gaps = [rng.randint(T_MSG, 3 * T_MSG) for _ in range(n)]
        jit = lambda rise: rng.randint(-JIT, JIT)                 # noqa: E731
    else:
        rate = {"fast": 1 - RATE_TOL, "slow": 1 + RATE_TOL}.get(corner, 1.0)
        gaps = [T_MSG] * n if corner != "slow" else [3 * T_MSG] * n
        off = {"narrow": (JIT, -JIT), "wide": (-JIT, JIT)}.get(corner, (0, 0))
        jit = lambda rise: off[0] if rise else off[1]             # noqa: E731
    return _render(_pulses(msgs, gaps, **kw), rate, jit, overlap)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


def _broken_crossed(msgs, rng):
    """EAST and WEST pins swapped: every message starts on WEST."""
    s = _encode(msgs, rng, None)
    return [((v & 1) << 1) | (v >> 1 & 1) for v in s]


def _broken_overlap(msgs, rng):
    """The next wire rises 60 samples early at every hand-over: both high."""
    return _encode(msgs, rng, None, overlap=60)


def _broken_check_order(msgs, rng):
    """Check digits sent low digit first."""
    return _encode(msgs, rng, None, order=lambda c: [c % 8, c // 8])


def _broken_long_pulse(msgs, rng):
    """Pulses held high 1.6 us instead of 0.8 us."""
    return _encode(msgs, rng, None, pulse=2 * T_PULSE)


BROKEN = {"crossed_wires": _broken_crossed, "handover_overlap": _broken_overlap,
          "check_order": _broken_check_order, "long_pulse": _broken_long_pulse}


def _message(bursts, probs, where):
    if bursts[0][0] != 0:
        probs.append(f"{where}: first burst on WEST")
        return None
    nb = len(bursts)
    if nb < 6 or (nb - 2) % 4:
        probs.append(f"{where}: {nb} bursts (must be 4n+2, n >= 1)")
        return None
    for w, c in bursts:
        if c > 8:
            probs.append(f"{where}: burst of {c} pulses (> 8)")
            return None
    ds = [c - 1 for w, c in bursts]
    body = ds[:-2]
    got = ds[-2] * 8 + ds[-1]
    if got != check(body):
        probs.append(f"{where}: check {got} != computed {check(body)}")
        return None
    return [body[i] * 512 + body[i + 1] * 64 + body[i + 2] * 8 + body[i + 3]
            for i in range(0, len(body), 4)]


def decode(samples):
    msgs, probs = [], []
    if not samples:
        return msgs, probs
    runs = [(k, sum(1 for _ in g)) for k, g in groupby(samples, key=lambda v: v & 3)]
    if runs[0][0] != 0:
        return msgs, ["capture does not begin with both wires low"]
    pos = runs[0][1]
    inmsg = bad = False
    bursts, start = [], 0
    last = len(runs) - 1
    for i in range(1, len(runs)):
        sym, n = runs[i]
        where = f"sample {pos}"
        if sym != 0:
            if not inmsg:
                inmsg, bad, bursts, start = True, False, [], pos
            if bad:
                pass
            elif sym == 3:
                probs.append(f"{where}: both wires high")
                bad = True
            elif runs[i - 1][0] != 0:
                probs.append(f"{where}: pulse follows a pulse with no space between")
                bad = True
            elif i == last:
                probs.append(f"{where}: capture ends with a wire high (message cut off)")
                bad = True
            elif not (W_PULSE[0] <= n <= W_PULSE[1]):
                probs.append(f"{where}: pulse of {n} samples")
                bad = True
            else:
                w = sym >> 1
                if bursts and bursts[-1][0] == w:
                    bursts[-1][1] += 1
                else:
                    bursts.append([w, 1])
        else:
            if n >= W_END or i == last:
                if n < W_END:
                    probs.append(f"{where}: capture ends {n} samples after the last pulse (message cut off)")
                    bad = True
                if not bad:
                    m = _message(bursts, probs, f"message at sample {start}")
                    if m is not None:
                        msgs.append(m)
                inmsg = False
            elif bad:
                pass
            elif not (W_SPACE[0] <= n <= W_SPACE[1]):
                probs.append(f"{where}: both wires low for {n} samples")
                bad = True
        pos += n
    return msgs, probs
