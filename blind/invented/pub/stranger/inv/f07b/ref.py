"""f07b: SEESAW. Two wires, no clock. The wires take turns; each turn is a
burst of 1-4 toggles on one wire, and the number of toggles is a base-4 digit.
The switch to the other wire, not time, separates digits. Two long bursts
(5 or 6 toggles, one per wire, each leaving its wire at 0) end the frame.
"""
import random   # noqa: F401

NAME = "SEESAW"
WIRES = ["A", "B"]
IDLE = [0, 0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow"]

STEP = 50                                   # sender: edge to next edge, samples
GAP_MIN, GAP_NOM, GAP_MAX = 1000, 1500, 2500  # last edge of a frame to first of next
LEAD = 1100
TAIL = 2000
IV_MIN = 30        # receiver: shorter edge interval is an error
IV_MAX = 150       # longer interval ends a frame
GAP_RX = 500       # gap between frames must be at least this


def crc8(data, init=0xFF):
    c = init
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x1D) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [{"tag": 0, "data": []}, {"tag": 15, "data": [255] * 14}]
    while len(out) < n:
        k = rng.choice([0, 1, 2, 4, 7, 13, 14, rng.randint(0, 14)])
        out.append({"tag": rng.randrange(16), "data": [rng.randrange(256) for _ in range(k)]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 4 + 8 * len(msg["data"])


def frame_digits(msg, crc_over_tag=True):
    tag, data = msg["tag"], list(msg["data"])
    c = crc8(([tag] if crc_over_tag else []) + data)
    d = [tag >> 2 & 3, tag & 3]
    for b in data + [c]:
        d += [b >> 6 & 3, b >> 4 & 3, b >> 2 & 3, b & 3]
    return d


def frame_bursts(msg, crc_over_tag=True, ends=2, first_wire=0):
    """-> list of (wire, count)."""
    out = []
    w = first_wire
    lv = [0, 0]
    for dg in frame_digits(msg, crc_over_tag):
        out.append((w, dg + 1))
        lv[w] ^= (dg + 1) & 1
        w ^= 1
    for _ in range(ends):
        n = 5 if lv[w] else 6
        out.append((w, n))
        lv[w] = 0
        w ^= 1
    return out


def _timing(rng, corner):
    tol = RATE_TOL
    if corner == "nominal":
        return 1.0, (lambda: GAP_NOM), (lambda i: 0)
    if corner == "fast":
        return 1 - tol, (lambda: GAP_MIN), (lambda i: 2 if i % 2 else -2)
    if corner == "slow":
        return 1 + tol, (lambda: GAP_MAX), (lambda i: -2 if i % 2 else 2)
    return (rng.uniform(1 - tol, 1 + tol), (lambda: rng.randint(GAP_MIN, GAP_MAX)),
            (lambda i: rng.randint(-2, 2)))


def _render(edges, end):
    edges = sorted(edges)
    out, lvl, pos = [], 0, 0
    for t, w in edges:
        if t > pos:
            out.extend([lvl] * (t - pos))
            pos = t
        lvl ^= 1 << w
    out.extend([lvl] * (end - pos))
    return out


def _encode(msgs, rng, corner=None, bursts_of=frame_bursts, step=STEP):
    rate, gap, jit = _timing(rng, corner)
    edges = []
    cum = 0.0
    k = 0
    for mi, msg in enumerate(msgs):
        if mi:
            cum += gap()
        first = True
        for w, n in bursts_of(msg):
            for _ in range(n):
                if not first:
                    cum += step
                first = False
                edges.append((LEAD + int(round(cum * rate)) + jit(k), w))
                k += 1
    end = max(t for t, w in edges) + TAIL
    return _render(edges, end)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


def _broken_too_fast(msgs, rng):
    """Edges 0.5 us apart: below the 0.6 us minimum."""
    return _encode(msgs, rng, None, step=25)


def _broken_one_end_burst(msgs, rng):
    """Only the first end burst; the other wire may be left high."""
    return _encode(msgs, rng, None, bursts_of=lambda m: frame_bursts(m, ends=1))


def _broken_crc_without_tag(msgs, rng):
    """CRC computed over the data bytes only."""
    return _encode(msgs, rng, None, bursts_of=lambda m: frame_bursts(m, crc_over_tag=False))


def _broken_starts_on_b(msgs, rng):
    """Sender starts each frame on wire B (wires crossed in the sender)."""
    return _encode(msgs, rng, None, bursts_of=lambda m: frame_bursts(m, first_wire=1))


BROKEN = {"too_fast": _broken_too_fast, "one_end_burst": _broken_one_end_burst,
          "crc_without_tag": _broken_crc_without_tag, "starts_on_b": _broken_starts_on_b}


# ------------------------------------------------------------------ decoder
def _edges(samples):
    out = []
    prev = samples[0] & 3
    t = 0
    for v in samples:
        v &= 3
        if v != prev:
            ch = v ^ prev
            if ch & 1:
                out.append((t, 0))
            if ch & 2:
                out.append((t, 1))
            prev = v
        t += 1
    return out, prev


def _parse(frame, lv0, problems):
    """frame: edges (t, wire); lv0: [level A, level B] before it."""
    t0 = frame[0][0]
    lv = list(lv0)
    bursts = []      # [wire, count, level after]
    for t, w in frame:
        lv[w] ^= 1
        if bursts and bursts[-1][0] == w:
            bursts[-1][1] += 1
            bursts[-1][2] = lv[w]
        else:
            bursts.append([w, 1, lv[w]])
    if bursts[0][0] != 0:
        problems.append(f"frame at sample {t0}: starts on wire B")
        return None
    j = next((i for i, b in enumerate(bursts) if b[1] >= 5), None)
    if j is None:
        problems.append(f"frame at sample {t0}: no end burst (cut off)")
        return None
    tail = bursts[j:]
    if len(tail) != 2 or any(b[1] > 6 or b[1] < 5 or b[2] != 0 for b in tail):
        problems.append(f"frame at sample {t0}: bad end bursts")
        return None
    dg = [b[1] - 1 for b in bursts[:j]]
    D = len(dg)
    if D < 6 or D > 62 or (D - 2) % 4:
        problems.append(f"frame at sample {t0}: bad length ({D} digits)")
        return None
    tag = dg[0] * 4 + dg[1]
    by = [dg[i] * 64 + dg[i + 1] * 16 + dg[i + 2] * 4 + dg[i + 3] for i in range(2, D, 4)]
    if crc8([tag] + by[:-1]) != by[-1]:
        problems.append(f"frame at sample {t0}: check fails")
        return None
    return {"tag": tag, "data": by[:-1]}


def decode(samples):
    problems, msgs = [], []
    try:
        if not samples:
            return [], []
        s0 = samples[0] & 3
        if s0 != 0:
            problems.append("wires not idle (0, 0) at the start of the capture")
        edges, last = _edges(samples)
        frames, cur = [], []
        for e in edges:
            if cur:
                d = e[0] - cur[-1][0]
                if d < IV_MIN:
                    problems.append(f"edges {d} samples apart at sample {e[0]} (< {IV_MIN})")
                    cur.append(e)
                elif d <= IV_MAX:
                    cur.append(e)
                else:
                    if d < GAP_RX:
                        problems.append(f"gap of {d} samples between frames at {e[0]} (< {GAP_RX})")
                    frames.append(cur)
                    cur = [e]
            else:
                cur = [e]
        if cur:
            frames.append(cur)
        lv = [s0 & 1, s0 >> 1 & 1]
        for fr in frames:
            msg = _parse(fr, lv, problems)
            for t, w in fr:
                lv[w] ^= 1
            if msg is not None:
                msgs.append(msg)
        if last != 0:
            problems.append("wires not idle (0, 0) at the end of the capture")
    except Exception as e:     # noqa: BLE001
        problems.append(f"internal: {e!r}")
    return msgs, problems
