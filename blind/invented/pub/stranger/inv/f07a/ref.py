"""f07a: TRITOGGLE. Two wires, no clock. Every event toggles wire P, wire Q,
or both together (a ternary symbol). Two trits carry three bits; the pair
(both, both) ends the frame; one homing event returns the wires to 0.
"""
import random   # noqa: F401

NAME = "TRITOGGLE"
WIRES = ["P", "Q"]
IDLE = [0, 0]
RATE_TOL = 0.05
CORNERS = ["nominal", "fast", "slow"]

# sender timing, in samples (20 ns)
SP_MIN, SP_NOM, SP_MAX = 60, 75, 150        # event start to next event start
GAP_MIN, GAP_NOM, GAP_MAX = 1000, 1500, 2000  # last event of a frame to first of next
LEAD = 1100                                  # idle before the first edge
TAIL = 2000                                  # idle after the last edge
# receiver limits, in samples
PAIR_MAX = 20      # two edges on different wires this close form one "both" event
EV_MIN = 40        # shorter event interval: error
EV_MAX = 200       # longer interval ends a frame
GAP_RX = 500       # interval between frames must be at least this

TRIT = {1: 0, 2: 1, 3: 2}     # event mask -> trit (P=0, Q=1, both=2)
MASK = {0: 1, 1: 2, 2: 3}


def crc8(data, init=0x00):
    c = init
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x31) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255] * 16]
    while len(out) < n:
        k = rng.choice([1, 2, 3, 5, 8, 13, 15, 16, rng.randint(1, 16)])
        out.append([rng.randrange(256) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def frame_trits(msg, crc_init=0x00, lsb=False):
    """Message -> list of trits (data pairs then the end mark)."""
    by = list(msg) + [crc8(msg, crc_init)]
    bits = []
    for b in by:
        rng_ = range(8) if lsb else range(7, -1, -1)
        bits += [(b >> i) & 1 for i in rng_]
    while len(bits) % 3:
        bits.append(0)
    trits = []
    for i in range(0, len(bits), 3):
        v = bits[i] * 4 + bits[i + 1] * 2 + bits[i + 2]
        trits += [v // 3, v % 3]
    return trits + [2, 2]


def _timing(rng, corner):
    tol = RATE_TOL
    if corner == "nominal":
        return dict(rate=1.0, sp=lambda: SP_NOM, gap=lambda: GAP_NOM, jit=lambda w: 0)
    if corner == "fast":
        return dict(rate=1 - tol, sp=lambda: SP_MIN, gap=lambda: GAP_MIN,
                    jit=lambda w: 2 if w == 0 else -2)
    if corner == "slow":
        return dict(rate=1 + tol, sp=lambda: SP_MAX, gap=lambda: GAP_MAX,
                    jit=lambda w: -2 if w == 0 else 2)
    rate = rng.uniform(1 - tol, 1 + tol)
    return dict(rate=rate, sp=lambda: rng.randint(SP_MIN, SP_MAX),
                gap=lambda: rng.randint(GAP_MIN, GAP_MAX), jit=lambda w: rng.randint(-2, 2))


def _render(edges, end):
    """edges: list of (t, wire); returns samples (two wires, idle 0)."""
    edges = sorted(edges)
    out = []
    lvl = 0
    pos = 0
    for t, w in edges:
        if t > pos:
            out.extend([lvl] * (t - pos))
            pos = t
        lvl ^= 1 << w
    out.extend([lvl] * (end - pos))
    return out


def _encode(msgs, rng, corner=None, trits_of=frame_trits, homing=True,
            skew=0, sp_override=None):
    tm = _timing(rng, corner)
    rate = tm["rate"]
    edges = []
    cum = 0.0           # nominal time (before rate) of the next event
    first = True
    for msg in msgs:
        if not first:
            cum += tm["gap"]()
        first = False
        evs = [MASK[t] for t in trits_of(msg)]
        st = 0
        for m in evs:
            st ^= m
        if homing and st:
            evs.append(st)
        for i, m in enumerate(evs):
            if i:
                cum += sp_override if sp_override else tm["sp"]()
            t0 = LEAD + int(round(cum * rate))
            for w in (0, 1):
                if m >> w & 1:
                    t = t0 + tm["jit"](w) + (skew if (w == 1 and m == 3) else 0)
                    edges.append((t, w))
    end = max(t for t, w in edges) + TAIL
    return _render(edges, end)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


def _broken_crc_init(msgs, rng):
    """CRC computed with init 0xFF instead of 0x00."""
    return _encode(msgs, rng, None, trits_of=lambda m: frame_trits(m, crc_init=0xFF))


def _broken_lsb_first(msgs, rng):
    """Bytes sent least significant bit first."""
    return _encode(msgs, rng, None, trits_of=lambda m: frame_trits(m, lsb=True))


def _broken_no_homing(msgs, rng):
    """Sender forgets the homing event after the end mark."""
    return _encode(msgs, rng, None, homing=False)


def _broken_skewed_both(msgs, rng):
    """Q lags P by 600 ns on 'both' events (slow buffer on one wire)."""
    return _encode(msgs, rng, None, skew=30)


def _broken_too_fast(msgs, rng):
    """Events 0.7 us apart, below the minimum spacing."""
    return _encode(msgs, rng, None, sp_override=35)


BROKEN = {"crc_init_ff": _broken_crc_init, "lsb_first": _broken_lsb_first,
          "no_homing": _broken_no_homing, "skewed_both": _broken_skewed_both,
          "too_fast": _broken_too_fast}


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


def _events(edges):
    ev = []
    i, n = 0, len(edges)
    while i < n:
        t, w = edges[i]
        if i + 1 < n and edges[i + 1][1] != w and edges[i + 1][0] - t <= PAIR_MAX:
            ev.append((t, 3))
            i += 2
        else:
            ev.append((t, 1 << w))
            i += 1
    return ev


def _parse(frame, st0, problems):
    """frame: list of (t, mask); st0: wire levels before it. -> msg or None."""
    t0 = frame[0][0]
    trits = [TRIT[m] for t, m in frame]
    end = None
    for j in range(0, len(trits) - 1, 2):
        if trits[j] == 2 and trits[j + 1] == 2:
            end = j
            break
    if end is None:
        problems.append(f"frame at sample {t0}: no end mark (cut off)")
        return None
    st = st0
    for t, m in frame[:end + 2]:
        st ^= m
    rest = frame[end + 2:]
    if st == 0 and rest:
        problems.append(f"frame at sample {t0}: events after the end mark")
        return None
    if st and (len(rest) != 1 or rest[0][1] != st):
        problems.append(f"frame at sample {t0}: wrong or missing homing event")
        return None
    bits = []
    for j in range(0, end, 2):
        v = trits[j] * 3 + trits[j + 1]
        bits += [v >> 2 & 1, v >> 1 & 1, v & 1]
    m = len(bits) // 8
    r = len(bits) - 8 * m
    if r > 2 or m < 2 or m > 17:
        problems.append(f"frame at sample {t0}: bad length ({end // 2} pairs)")
        return None
    if any(bits[8 * m:]):
        problems.append(f"frame at sample {t0}: padding bits not 0")
        return None
    by = [int("".join(map(str, bits[8 * i:8 * i + 8])), 2) for i in range(m)]
    if crc8(by[:-1]) != by[-1]:
        problems.append(f"frame at sample {t0}: check fails")
        return None
    return by[:-1]


def decode(samples):
    problems, msgs = [], []
    try:
        if not samples:
            return [], []
        s0 = samples[0] & 3
        if s0 != 0:
            problems.append("wires not idle (0, 0) at the start of the capture")
        edges, last = _edges(samples)
        events = _events(edges)
        frames, cur = [], []
        for ev in events:
            if cur:
                d = ev[0] - cur[-1][0]
                if d < EV_MIN:
                    problems.append(f"events {d} samples apart at sample {ev[0]} (< {EV_MIN})")
                    cur.append(ev)
                elif d <= EV_MAX:
                    cur.append(ev)
                else:
                    if d < GAP_RX:
                        problems.append(f"gap of {d} samples between frames at {ev[0]} (< {GAP_RX})")
                    frames.append(cur)
                    cur = [ev]
            else:
                cur = [ev]
        if cur:
            frames.append(cur)
        st = s0
        for fr in frames:
            msg = _parse(fr, st, problems)
            for t, m in fr:
                st ^= m
            if msg is not None:
                msgs.append(msg)
        if last != 0:
            problems.append("wires not idle (0, 0) at the end of the capture")
    except Exception as e:     # noqa: BLE001
        problems.append(f"internal: {e!r}")
    return msgs, problems
