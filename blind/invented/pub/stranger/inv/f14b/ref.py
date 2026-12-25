"""f14b: SEESAW. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

Two wires, idle low. Short pulses alternate between wire A and wire B
(A, B, A, B, ... A). The idle gap between one pulse and the next (measured
across the two wires) is one of four lengths and carries two bits. The data
bytes and a rotate-xor check byte follow one another; a long gap ends the
message.
"""
import itertools
import random   # noqa: F401

NAME = "SEESAW"
WIRES = ["A", "B"]
IDLE = [0, 0]
RATE_TOL = 0.04
CORNERS = ["nominal", "fast", "slow", "fast_jitter", "slow_jitter"]

PULSE = 40
PULSE_WIN = (25, 55)
GAPS = [60, 135, 210, 285]                     # symbol 0..3
GAP_WIN = [(35, 85), (110, 160), (185, 235), (260, 310)]
END_MIN = 1500
LEAD_IDLE = 1500
TAIL_IDLE = 2500
MSG_GAP = (2500, 4000)
MAX_BYTES = 16


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255] * MAX_BYTES, [0x12, 0xC4]]
    while len(out) < n:
        k = rng.randint(1, MAX_BYTES)
        out.append([rng.randrange(256) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def check(data):
    c = len(data)
    for b in data:
        c = ((c << 1) | (c >> 7)) & 0xFF
        c ^= b
    return c


def msg_symbols(data, lsb_pair_first=False, check_fn=check):
    syms = []
    for b in list(data) + [check_fn(data)]:
        pairs = [b >> 6 & 3, b >> 4 & 3, b >> 2 & 3, b & 3]
        syms.extend(pairs[::-1] if lsb_pair_first else pairs)
    return syms


def render(segs, rng, corner):
    """segs: [(value, nominal)], value = combined wire bits. First and last
    are idle and exact; every inner edge gets the rate and jitter."""
    tol = RATE_TOL
    if corner == "nominal":
        rate, jit = 1.0, None
    elif corner in ("fast", "fast_jitter"):
        rate, jit = 1 - tol, ("alt" if corner == "fast_jitter" else None)
    elif corner in ("slow", "slow_jitter"):
        rate, jit = 1 + tol, ("alt" if corner == "slow_jitter" else None)
    else:
        rate, jit = rng.uniform(1 - tol, 1 + tol), "rand"
    base = segs[0][1]
    out = [segs[0][0]] * base
    prev_edge, t_nom = base, 0.0
    for i in range(1, len(segs)):
        if i > 1:
            if jit == "rand":
                j = rng.uniform(-2, 2)
            elif jit == "alt":
                j = 2 if i % 2 else -2
            else:
                j = 0
            edge = base + int(round(t_nom * rate + j))
            out.extend([segs[i - 1][0]] * (edge - prev_edge))
            prev_edge = edge
        t_nom += segs[i][1]
    out.extend([segs[-1][0]] * segs[-1][1])
    return out


def _encode(msgs, rng, corner, msg_gap=None, first_wire=1, gaps=GAPS, **kw):
    segs = [(0, LEAD_IDLE)]
    for i, m in enumerate(msgs):
        w = first_wire
        segs.append((w, PULSE))
        for s in msg_symbols(m, **kw):
            w = 3 - w
            segs.append((0, gaps[s]))
            segs.append((w, PULSE))
        if i < len(msgs) - 1:
            g = MSG_GAP[0] if corner and corner != "nominal" else (
                3000 if corner == "nominal" else rng.randint(*MSG_GAP))
            segs.append((0, msg_gap or g))
    segs.append((0, TAIL_IDLE))
    return render(segs, rng, corner)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


def _broken_wires_swapped(msgs, rng):
    """A and B connected the wrong way round: every message starts on B."""
    return _encode(msgs, rng, None, first_wire=2)


def _broken_lsb_pair_first(msgs, rng):
    """Each byte's two-bit symbols sent least significant pair first."""
    return _encode(msgs, rng, None, lsb_pair_first=True)


def _broken_check_seed(msgs, rng):
    """Check started at 0 instead of at the byte count."""
    def bad(data):
        c = 0
        for b in data:
            c = (((c << 1) | (c >> 7)) & 0xFF) ^ b
        return c
    return _encode(msgs, rng, None, check_fn=bad)


def _broken_gap_steps(msgs, rng):
    """Gap step of 1.2 us instead of 1.5 us (60, 120, 180, 240 samples)."""
    return _encode(msgs, rng, None, gaps=[60, 120, 180, 240])


def _broken_short_msg_gap(msgs, rng):
    """Only 16 us (800 samples) of idle between messages."""
    return _encode(msgs, rng, None, msg_gap=800)


BROKEN = {"wires_swapped": _broken_wires_swapped,
          "lsb_pair_first": _broken_lsb_pair_first,
          "check_seed_zero": _broken_check_seed,
          "gap_steps": _broken_gap_steps,
          "short_message_gap": _broken_short_msg_gap}


def _gap_symbol(n):
    if n >= END_MIN:
        return "E"
    for s, (lo, hi) in enumerate(GAP_WIN):
        if lo <= n <= hi:
            return s
    return None


def decode(samples):
    msgs, problems = [], []
    if not samples:
        return msgs, problems
    rs = [(k, sum(1 for _ in g)) for k, g in itertools.groupby(s & 3 for s in samples)]
    if rs[0][0] != 0:
        return msgs, ["capture does not begin idle (both wires low)"]
    if len(rs) == 1:
        return msgs, problems
    if rs[-1][0] != 0 or rs[-1][1] < END_MIN:
        problems.append("message cut off at the end of the capture")
    pos = rs[0][1]
    wires, syms, bad = [], [], False
    prev = 0
    for idx in range(1, len(rs)):
        v, n = rs[idx]
        last = idx == len(rs) - 1
        if v == 3:
            problems.append(f"both wires high at {pos}")
            bad = True
        elif v in (1, 2):
            if prev != 0:
                problems.append(f"pulse at {pos} directly after another pulse")
                bad = True
            if not (PULSE_WIN[0] <= n <= PULSE_WIN[1]):
                problems.append(f"pulse of {n} samples at {pos} outside {PULSE_WIN}")
                bad = True
            wires.append(v)
        else:
            s = _gap_symbol(n)
            if last and s != "E":
                break
            if s is None:
                problems.append(f"gap of {n} samples at {pos} outside every class")
                bad = True
            elif s == "E":
                if not bad:
                    m, p = _parse(wires, syms)
                    if p:
                        problems.append(f"message ending at {pos}: {p}")
                    else:
                        msgs.append(m)
                wires, syms, bad = [], [], False
            else:
                syms.append(s)
        prev = v
        pos += n
    return msgs, problems


def _parse(wires, syms):
    for i, w in enumerate(wires):
        if w != (1 if i % 2 == 0 else 2):
            return None, f"pulse {i} on wire {'A' if w == 1 else 'B'}, breaks A,B alternation"
    if len(syms) % 4 or not 8 <= len(syms) <= 4 * (MAX_BYTES + 1):
        return None, f"{len(syms)} gap symbols (need 8..68, a multiple of 4)"
    by = [syms[i] << 6 | syms[i + 1] << 4 | syms[i + 2] << 2 | syms[i + 3]
          for i in range(0, len(syms), 4)]
    data, c = by[:-1], by[-1]
    if check(data) != c:
        return None, f"check byte {c:#04x} != computed {check(data):#04x}"
    return data, None
