"""f11b: SKEW-PAIR. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

Two wires, both idle high. Each message opens with a quadrature
"announce": A falls, B falls, A rises, B rises, 4 units apart (12 units),
from which the receiver learns the unit U. Then cells 6U apart: in every
cell both wires toggle once; which wire leads (1 bit) and the lag of the
other wire, 1..4 U (2 bits), carry 3 bits. See SPEC.md.
"""
import random   # noqa: F401

NAME = "SKEW-PAIR"
WIRES = ["A", "B"]
IDLE = [1, 1]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "mixed"]

U_MIN, U_NOM, U_MAX = 50, 100, 150     # samples (1.0, 2.0, 3.0 us)
S_LO, S_HI = 570, 1870                 # accepted announce length 12U (samples)
GAP_MIN = 1000
CELL = 6
JIT = 2


def crc8(data):
    c = 0xFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x31) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [{"data": []}, {"data": [0xFF] * 15}, {"data": [0x00] * 15}]
    while len(out) < n:
        k = rng.randint(0, 15)
        out.append({"data": [rng.randrange(256) for _ in range(k)]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg["data"])


def bitstream(data, crc_fn=crc8, pad=True):
    n = len(data)
    bits = [n >> s & 1 for s in (3, 2, 1, 0)]
    for b in list(data) + [crc_fn([n] + list(data))]:
        bits += [b >> s & 1 for s in range(7, -1, -1)]
    if pad:
        c = -(-len(bits) // 3)
        c += c & 1
        bits += [0] * (3 * c - len(bits))
    else:
        bits += [0] * (-len(bits) % 3)
    return bits


def symbols(data, **kw):
    b = bitstream(data, **kw)
    return [b[i] << 2 | b[i + 1] << 1 | b[i + 2] for i in range(0, len(b), 3)]


def message_edges(syms, cell=CELL, lag_of=lambda v: (v & 3) + 1, lead_of=lambda v: v >> 2,
                  train=((0, 0), (4, 1), (8, 0), (12, 1))):
    """[(time in units, wire)] for one message."""
    ev = list(train)
    t = train[-1][0] + cell
    for v in syms:
        w = lead_of(v)
        ev.append((t, w))
        ev.append((t + lag_of(v), 1 - w))
        t += cell
    return ev


def _render(msg_events):
    """msg_events: list of (start_sample, U, [(units, wire)], jitter_fn)."""
    edges = []
    for t0, u, ev, jf in msg_events:
        for i, (k, w) in enumerate(ev):
            edges.append((int(round(t0 + k * u)) + jf(i), w))
    edges.sort()
    length = edges[-1][0] + GAP_MIN + 500
    lvl = [1, 1]
    out = [0] * length
    cur = 3
    pos = 0
    for t, w in edges:
        for i in range(pos, t):
            out[i] = cur
        pos = t
        lvl[w] ^= 1
        cur = lvl[0] | lvl[1] << 1
    for i in range(pos, length):
        out[i] = cur
    return out


def _timing(n, rng, corner):
    if corner == "nominal":
        return [U_NOM] * n, [2000] * n, (lambda i: 0)
    if corner == "fast":
        return [U_MIN * (1 - RATE_TOL)] * n, [GAP_MIN + 10] * n, (lambda i: JIT if i % 2 else -JIT)
    if corner == "slow":
        return [U_MAX * (1 + RATE_TOL)] * n, [GAP_MIN + 10] * n, (lambda i: -JIT if i % 2 else JIT)
    if corner == "mixed":
        us = [(U_MIN * (1 - RATE_TOL) if i % 2 else U_MAX * (1 + RATE_TOL)) for i in range(n)]
        return us, [GAP_MIN + 10] * n, (lambda i: JIT if (i // 2) % 2 else -JIT)
    r = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    us = [rng.uniform(U_MIN, U_MAX) * r for _ in range(n)]
    gaps = [rng.randint(GAP_MIN + 10, 4000) for _ in range(n)]
    return us, gaps, (lambda i: rng.randint(-JIT, JIT))


def _encode(evlists, us, gaps, jf):
    t = 1000.0 + gaps[0]
    plan = []
    for ev, u, g in zip(evlists, us, gaps):
        plan.append((t, u, ev, jf))
        t += ev[-1][0] * u + g
    return _render(plan)


def encode(msgs, rng, corner=None):
    us, gaps, jf = _timing(len(msgs), rng, corner)
    return _encode([message_edges(symbols(m["data"])) for m in msgs], us, gaps, jf)


# ------------------------------------------------------------ broken senders

def _rand(msgs, rng):
    return _timing(len(msgs), rng, None)


def _broken_crc_init_zero(msgs, rng):
    """CRC register started at 0x00 instead of 0xFF."""
    def bad(data):
        c = 0
        for b in data:
            c ^= b
            for _ in range(8):
                c = ((c << 1) ^ 0x31) & 0xFF if c & 0x80 else (c << 1) & 0xFF
        return c if c != crc8(data) else c ^ 1
    us, gaps, jf = _rand(msgs, rng)
    return _encode([message_edges(symbols(m["data"], crc_fn=bad)) for m in msgs], us, gaps, jf)


def _broken_wires_swapped(msgs, rng):
    """A and B connected the wrong way round."""
    s = encode(msgs, rng)
    return [((x & 1) << 1) | (x >> 1 & 1) for x in s]


def _broken_cell_5(msgs, rng):
    """Cells 5 units apart instead of 6."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode([message_edges(symbols(m["data"]), cell=5) for m in msgs], us, gaps, jf)


def _broken_lag_from_zero(msgs, rng):
    """Lag coded as 0..3 units: lag 0 sent as near-simultaneous edges (1 unit short)."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode([message_edges(symbols(m["data"]), lag_of=lambda v: (v & 3) + 0.25 if (v & 3) == 0 else (v & 3))
                    for m in msgs], us, gaps, jf)


def _broken_lead_inverted(msgs, rng):
    """Lead bit inverted: B leading sent for 0, A leading for 1."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode([message_edges(symbols(m["data"]), lead_of=lambda v: 1 - (v >> 2)) for m in msgs],
                   us, gaps, jf)


def _broken_short_gap(msgs, rng):
    """Messages 8 us apart."""
    us, gaps, jf = _rand(msgs, rng)
    return _encode([message_edges(symbols(m["data"])) for m in msgs], us, [400] * len(msgs), jf)


BROKEN = {
    "crc_init_zero": _broken_crc_init_zero,
    "wires_swapped": _broken_wires_swapped,
    "cell_5_units": _broken_cell_5,
    "lag_from_zero": _broken_lag_from_zero,
    "lead_inverted": _broken_lead_inverted,
    "short_gap": _broken_short_gap,
}


# ------------------------------------------------------------ strict decoder

def _is(d, S, k):
    return abs(48 * d - 4 * k * S) <= S


def decode(samples):
    msgs, problems = [], []
    try:
        if not samples:
            return [], []
        prev = samples[0] & 3
        if prev != 3:
            return [], ["capture does not start at idle (both wires high)"]
        edges = []          # (time, wire, new level), by time then wire
        for i, s in enumerate(samples):
            s &= 3
            if s != prev:
                ch = s ^ prev
                if ch & 1:
                    edges.append((i, 0, s & 1))
                if ch & 2:
                    edges.append((i, 1, s >> 1 & 1))
                prev = s
        E = len(edges)
        i = 0
        last_end = None
        while i < E:
            t0 = edges[i][0]
            if last_end is not None and t0 - last_end < GAP_MIN:
                problems.append(f"gap of {t0 - last_end} samples before message at {t0}")
                break
            if i + 3 >= E:
                problems.append(f"message at {t0} cut off in the announce")
                break
            want = ((0, 0), (1, 0), (0, 1), (1, 1))
            if any(edges[i + j][1:] != want[j] for j in range(4)):
                problems.append(f"announce at {t0} is not A fall, B fall, A rise, B rise")
                break
            S = edges[i + 3][0] - t0
            if not (S_LO <= S <= S_HI):
                problems.append(f"announce length {S} outside {S_LO}..{S_HI} at {t0}")
                break
            if not all(_is(edges[i + j + 1][0] - edges[i + j][0], S, 4) for j in range(3)):
                problems.append(f"announce at {t0}: edges not 4 units apart")
                break
            ref_t = edges[i + 3][0]
            p = i + 4
            bits = []
            ncells = None
            bad = False
            c = 0
            while ncells is None or c < ncells:
                if p + 1 >= E:
                    problems.append(f"message at {t0} cut off")
                    bad = True
                    break
                (tf, wf, _), (tg, wg, _) = edges[p], edges[p + 1]
                if not _is(tf - ref_t, S, CELL):
                    problems.append(f"cell {c} at {tf}: not {CELL} units after the previous cell")
                    bad = True
                    break
                if wg == wf:
                    problems.append(f"cell {c} at {tf}: second edge on the same wire")
                    bad = True
                    break
                lag = next((k for k in (1, 2, 3, 4) if _is(tg - tf, S, k)), None)
                if lag is None:
                    problems.append(f"cell {c} at {tf}: lag {tg - tf} samples is not 1..4 units")
                    bad = True
                    break
                v = wf << 2 | (lag - 1)
                bits += [v >> 2 & 1, v >> 1 & 1, v & 1]
                ref_t = tf
                p += 2
                c += 1
                if c == 2:
                    n = bits[0] << 3 | bits[1] << 2 | bits[2] << 1 | bits[3]
                    ncells = -(-(12 + 8 * n) // 3)
                    ncells += ncells & 1
            if bad:
                break
            nb = 12 + 8 * n
            if any(bits[nb:]):
                problems.append(f"message at {t0}: padding bits not zero")
                break
            vals = [int("".join(map(str, bits[4 + 8 * j:12 + 8 * j])), 2) for j in range(n + 1)]
            data, crc = vals[:-1], vals[-1]
            if crc8([n] + data) != crc:
                problems.append(f"check failed at {t0}: got {crc:#04x}, computed {crc8([n] + data):#04x}")
                break
            msgs.append({"data": data})
            last_end = edges[p - 1][0]
            i = p
        return msgs, problems
    except Exception as e:   # noqa: BLE001
        return msgs, problems + [f"internal error {e!r}"]
