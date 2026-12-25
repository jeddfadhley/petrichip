"""f04b: TURNSTILE. Two wires stepped like a quadrature encoder; each step's
direction is one bit. A frame opens with a forward full turn, closes with a
backward full turn and parks back at the idle state; a stuffed forward step
after every three data zeros keeps a backward full turn out of the data.
See SPEC.md.
"""
import random   # noqa: F401

NAME = "TURNSTILE"
WIRES = ["A", "B"]
IDLE = [1, 1]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "fast_jitter"]

T = 50                      # samples per step (1 us)
STEP_MIN, STEP_MAX = 43, 57
QUIET = 500                 # samples without an edge that end a frame
GAP_NOM = 1500
LEAD = 1500
IDLE_STATE = 3


def check8(data):
    c = 0
    for b in data:
        c = (((c << 1) | (c >> 7)) & 0xFF)
        c = (c + b) & 0xFF
    return c


def messages(rng):
    n = rng.randint(8, 16)
    out = [{"addr": 0, "data": []}, {"addr": 15, "data": [rng.randrange(256) for _ in range(15)]},
           {"addr": rng.randrange(16), "data": [0] * rng.randint(1, 15)},
           {"addr": rng.randrange(16), "data": [255] * rng.randint(1, 15)}]
    while len(out) < n:
        k = rng.randint(0, 15)
        out.append({"addr": rng.randrange(16),
                    "data": [rng.choice((0, 255, rng.randrange(256))) for _ in range(k)]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 4 + 8 * len(msg["data"])


def frame_steps(msg, stuff=True, park=True, msb=False, checkf=check8):
    """Steps of one frame: +1 forward, -1 backward."""
    data = [msg["addr"] << 4 | len(msg["data"])] + list(msg["data"])
    data.append(checkf(data))
    bits = []
    for b in data:
        order = range(7, -1, -1) if msb else range(8)
        bits += [b >> k & 1 for k in order]
    raw, zeros = [], 0
    for x in bits:
        raw.append(1 if x else -1)
        zeros = 0 if x else zeros + 1
        if zeros == 3 and stuff:
            raw.append(1)
            zeros = 0
    steps = [1] * 4 + raw + [-1] * 4
    if park:
        steps += [1] * ((-sum(steps)) % 4)
    return steps


def _render(frames, f, jit, gaps, step=T):
    t = LEAD
    ev = []                              # (nominal time, step)
    for k, st in enumerate(frames):
        if k:
            t += gaps[k - 1]
        for x in st:
            ev.append((t, x))
            t += step
        t -= step
    a, b = 1, 1
    edges = []
    for tn, x in ev:
        fwd = (x == 1)
        wire_a = (a == b) == fwd         # forward toggles A when A==B
        if wire_a:
            a ^= 1
        else:
            b ^= 1
        edges.append((int(round(tn * f)) + jit(), a | b << 1))
    end = edges[-1][0] + LEAD
    s, cur, p = [], 3, 0
    for e, v in edges:
        s.extend([cur] * (e - p))
        cur, p = v, e
    s.extend([cur] * (end - p))
    return s


def _timing(rng, corner, n):
    if corner == "nominal":
        return 1.0, (lambda: 0), [GAP_NOM] * n
    if corner == "fast":
        return 1 - RATE_TOL, (lambda: 0), [GAP_NOM] * n
    if corner == "slow":
        return 1 + RATE_TOL, (lambda: 0), [GAP_NOM] * n
    if corner == "fast_jitter":
        st = [0]

        def j():
            st[0] ^= 1
            return 2 if st[0] else -2
        return 1 - RATE_TOL, j, [GAP_NOM] * n
    f = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    return f, (lambda: rng.randint(-2, 2)), [rng.randint(GAP_NOM, 3 * GAP_NOM) for _ in range(n)]


def encode(msgs, rng, corner=None, step=T, **kw):
    f, j, gaps = _timing(rng, corner, len(msgs))
    return _render([frame_steps(m, **kw) for m in msgs], f, j, gaps, step)


def _b_no_stuff(msgs, rng):
    return encode(msgs, rng, None, stuff=False)


def _b_no_park(msgs, rng):
    return encode(msgs, rng, None, park=False)


def _b_msb(msgs, rng):
    return encode(msgs, rng, None, msb=True)


def _b_fast(msgs, rng):
    return encode(msgs, rng, "nominal", step=40)


def _b_xor_check(msgs, rng):
    def x(d):
        c = 0
        for b in d:
            c ^= b
        return c
    return encode(msgs, rng, None, checkf=x)


BROKEN = {"no_stuffing": _b_no_stuff, "no_parking": _b_no_park, "msb_first": _b_msb,
          "steps_20pct_fast": _b_fast, "xor_check": _b_xor_check}


class _Err(Exception):
    pass


def _frame(steps):
    """steps: list of +1/-1 of one frame. Returns the message."""
    if len(steps) < 4 or steps[:4] != [1, 1, 1, 1]:
        raise _Err("frame does not open with four forward steps")
    rest = steps[4:]
    i, n = 0, len(rest)
    start = None
    while i < n:
        if rest[i] == -1:
            j = i
            while j < n and rest[j] == -1:
                j += 1
            if j - i >= 4:
                start, end = i, j
                break
            i = j
        else:
            i += 1
    if start is None:
        raise _Err("no closing turn (four backward steps) in the frame")
    raw = rest[:end - 4]
    park = rest[end:]
    if any(x != 1 for x in park) or len(park) > 3:
        raise _Err("steps after the closing turn are not 0-3 forward steps")
    if sum(steps) % 4:
        raise _Err("frame does not end at the idle state")
    bits, zeros, k = [], 0, 0
    while k < len(raw):
        x = raw[k]
        bits.append(1 if x == 1 else 0)
        zeros = 0 if x == 1 else zeros + 1
        k += 1
        if zeros == 3:
            if k >= len(raw):
                raise _Err("three data zeros not followed by a stuffed forward step")
            if raw[k] != 1:
                raise _Err("three data zeros not followed by a stuffed forward step")
            k += 1
            zeros = 0
    if len(bits) % 8:
        raise _Err(f"{len(bits)} data bits, not a whole number of bytes")
    data = [sum(bits[q + r] << r for r in range(8)) for q in range(0, len(bits), 8)]
    if len(data) < 2:
        raise _Err(f"frame has {len(data)} bytes (at least 2)")
    hdr = data[0]
    if (hdr & 15) != len(data) - 2:
        raise _Err(f"length field {hdr & 15} but {len(data) - 2} data bytes")
    if check8(data[:-1]) != data[-1]:
        raise _Err(f"check byte {data[-1]:#04x}, computed {check8(data[:-1]):#04x}")
    return {"addr": hdr >> 4, "data": data[1:-1]}


def decode(samples):
    msgs, probs = [], []
    try:
        if not samples:
            return [], []
        s0 = samples[0] & 3
        if s0 != IDLE_STATE:
            probs.append("capture does not start at the idle state (A=1, B=1)")
        frames, cur = [], None
        prev_t, prev = None, s0
        for t in range(1, len(samples)):
            v = samples[t] & 3
            if v == prev:
                continue
            d = v ^ prev
            if prev_t is None or t - prev_t >= QUIET:
                cur = {"start": t, "steps": [], "bad": None, "state0": prev}
                frames.append(cur)
            elif not STEP_MIN <= t - prev_t <= STEP_MAX:
                if cur["bad"] is None:
                    cur["bad"] = f"sample {t}: {t - prev_t} samples between edges (allowed {STEP_MIN}-{STEP_MAX}, or >= {QUIET} between frames)"
            if d == 3:
                if cur["bad"] is None:
                    cur["bad"] = f"sample {t}: both wires change in the same sample"
            else:
                a, b = prev & 1, prev >> 1 & 1
                fwd = (a == b) if d == 1 else (a != b)
                cur["steps"].append(1 if fwd else -1)
            prev, prev_t = v, t
        if prev != IDLE_STATE:
            probs.append("capture ends away from the idle state (inside a message)")
        for fr in frames:
            if fr["bad"]:
                probs.append(fr["bad"])
                continue
            if fr["state0"] != IDLE_STATE:
                probs.append(f"sample {fr['start']}: frame does not start at the idle state")
                continue
            try:
                msgs.append(_frame(fr["steps"]))
            except _Err as e:
                probs.append(f"frame at sample {fr['start']}: {e}")
    except Exception as e:  # noqa: BLE001
        probs.append(f"internal: {e!r}")
    return msgs, probs
