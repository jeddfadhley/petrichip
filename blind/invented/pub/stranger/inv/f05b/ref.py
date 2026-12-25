"""f05b: RAILFLIP-T2. Two wires, both idle low. Every bit is one toggle:
a toggle of wire Z is a 0, a toggle of wire O is a 1, one toggle every
1 us. The frame is protected by a time-varying CRC-8 (two polynomials,
alternating with the bit position) and closed by two parity bits that
bring both wires back to low.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is Z, bit 1 is O.
"""
import random   # noqa: F401

NAME = "RAILFLIP-T2"
WIRES = ["Z", "O"]
IDLE = [0, 0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "jitter"]

T = 50                  # bit period, samples (1 us)
BIT_LO, BIT_HI = 40, 60  # accepted edge-to-edge interval within a frame
GAP_MIN = 500           # an interval this long or longer separates frames
GAP_NOM = 20 * T
LEAD = 2000
POLY_EVEN, POLY_ODD = 0x07, 0x31
CRC_INIT = 0xFF


# ------------------------------------------------------------ messages
def messages(rng):
    n = rng.randint(8, 16)
    out = [{"ch": 0, "words": []}, {"ch": 7, "words": [65535] * 7},
           {"ch": 3, "words": [0] * 7},
           {"ch": rng.randrange(8), "words": [rng.randrange(65536) for _ in range(7)]}]
    while len(out) < n:
        out.append({"ch": rng.randrange(8),
                    "words": [rng.randrange(65536) for _ in range(rng.randint(0, 7))]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 6 + 16 * len(msg["words"])


# ------------------------------------------------------------ check
def crc(bits, twin=True):
    r = CRC_INIT
    for j, b in enumerate(bits):
        p = POLY_ODD if (twin and j % 2) else POLY_EVEN
        f = (r >> 7 & 1) ^ b
        r = (r << 1) & 0xFF
        if f:
            r ^= p
    return r


def _bits(v, n, lsb=False):
    b = [(v >> (n - 1 - i)) & 1 for i in range(n)]
    return b[::-1] if lsb else b


def closing(bits):
    zeros = bits.count(0)
    return [1, 1] if zeros % 2 == 0 else [0, 1]


def frame_bits(msg, twin=True, lsb_words=False, close=True):
    body = _bits(msg["ch"], 3) + _bits(len(msg["words"]), 3)
    sent = list(body)
    for w in msg["words"]:
        body += _bits(w, 16)
        sent += _bits(w, 16, lsb_words)
    c = _bits(crc(body, twin), 8)
    sent += c
    if close:
        sent += closing(sent)
    return sent


# ------------------------------------------------------------ encoder
def _timing(rng, corner, tol=RATE_TOL):
    if corner is None:
        r = 1 + rng.uniform(-tol, tol)
        return r, (lambda i: rng.randint(-2, 2)), (lambda: rng.randint(GAP_NOM, 2 * GAP_NOM))
    r = {"nominal": 1.0, "fast": 1 - tol, "slow": 1 + tol, "jitter": 1.0}[corner]
    if corner == "jitter":
        return r, (lambda i: 2 if i % 2 else -2), (lambda: GAP_NOM)
    return r, (lambda i: 0), (lambda: GAP_NOM)


def _render(frames, r, jit, gap, period=T):
    edges, t = [], LEAD
    for fi, bits in enumerate(frames):
        if fi:
            t += gap()
        for j, b in enumerate(bits):
            if j:
                t += period
            edges.append((t, b))
    end = t + LEAD
    ev = [(int(round(t * r)) + jit(i), w) for i, (t, w) in enumerate(edges)]
    total = int(round(end * r))
    out, lvl, pos = [], 0, 0
    for t, w in ev:
        out += [lvl] * (t - pos)
        pos = t
        lvl ^= 1 << w
    out += [lvl] * (total - pos)
    if lvl:                      # a broken sender may leave a wire high
        out += [lvl] * 1000
    return out


def encode(msgs, rng, corner=None):
    r, jit, gap = _timing(rng, corner)
    return _render([frame_bits(m) for m in msgs], r, jit, gap)


# ------------------------------------------------------------ broken
def _b_one_poly(msgs, rng):
    r, jit, gap = _timing(rng, None)
    return _render([frame_bits(m, twin=False) for m in msgs], r, jit, gap)


def _b_lsb_words(msgs, rng):
    r, jit, gap = _timing(rng, None)
    return _render([frame_bits(m, lsb_words=True) for m in msgs], r, jit, gap)


def _b_no_closing(msgs, rng):
    r, jit, gap = _timing(rng, None)
    return _render([frame_bits(m, close=False) for m in msgs], r, jit, gap)


def _b_slow(msgs, rng):
    return _render([frame_bits(m) for m in msgs], 1.0, lambda i: 0, lambda: GAP_NOM, period=62)


def _b_short_gap(msgs, rng):
    r, jit, gap = _timing(rng, None)
    return _render([frame_bits(m) for m in msgs], r, jit, lambda: 6 * T)


BROKEN = {"single_poly_crc": _b_one_poly, "words_lsb_first": _b_lsb_words,
          "no_closing_bits": _b_no_closing, "bit_period_1240ns": _b_slow,
          "gap_too_short": _b_short_gap}


# ------------------------------------------------------------ decoder
def _frame(bits):
    n = len(bits)
    if n < 6:
        return None, f"{n} bits, fewer than 6"
    k = bits[3] << 2 | bits[4] << 1 | bits[5]
    if n != 16 * k + 16:
        return None, f"{n} bits, but count {k} needs {16 * k + 16}"
    body = bits[:6 + 16 * k]
    got = 0
    for b in bits[6 + 16 * k:14 + 16 * k]:
        got = got << 1 | b
    want = crc(body)
    if got != want:
        return None, f"check {got:#04x} != computed {want:#04x}"
    if bits[14 + 16 * k:] != closing(bits[:14 + 16 * k]):
        return None, "closing bits wrong"
    ch = bits[0] << 2 | bits[1] << 1 | bits[2]
    words = []
    for i in range(k):
        w = 0
        for b in bits[6 + 16 * i:22 + 16 * i]:
            w = w << 1 | b
        words.append(w)
    return {"ch": ch, "words": words}, None


def _decode(samples):
    if not samples:
        return [], ["empty capture"]
    probs, msgs = [], []
    prev = samples[0] & 3
    if prev:
        probs.append("capture does not start with both wires low")
    edges = []
    for i, s in enumerate(samples):
        s &= 3
        if s != prev:
            d = s ^ prev
            if d == 3:
                probs.append(f"@{i}: both wires change in one sample")
                edges.append((i, 0))
                edges.append((i, 1))
            else:
                edges.append((i, d >> 1))
            prev = s
    N = len(samples)
    lv = samples[0] & 3
    frame, fstart, bad, last = None, 0, False, None

    def close(frame, fstart, bad, lv):
        if lv:
            probs.append(f"frame @{fstart}: wires not both low after its last edge")
            return
        if bad:
            return
        m, err = _frame(frame)
        if err:
            probs.append(f"frame @{fstart}: {err}")
        else:
            msgs.append(m)

    for t, w in edges:
        if last is None or t - last >= GAP_MIN:
            if last is None and t < GAP_MIN:
                probs.append(f"@{t}: first edge less than {GAP_MIN} samples into the capture")
            if frame is not None:
                close(frame, fstart, bad, lv)
            if lv:
                probs.append(f"@{t}: frame starts with a wire high")
            frame, fstart, bad = [], t, False
        elif not BIT_LO <= t - last <= BIT_HI:
            if not bad:
                probs.append(f"@{t}: interval {t - last} samples, not {BIT_LO}..{BIT_HI} or >= {GAP_MIN}")
            bad = True
        frame.append(w)
        lv ^= 1 << w
        last = t
    if frame is not None:
        if N - last < GAP_MIN:
            probs.append(f"frame @{fstart}: capture ends {N - last} samples after its last edge (cut off)")
        else:
            close(frame, fstart, bad, lv)
    elif lv:
        probs.append("wires not low")
    return msgs, probs


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:      # noqa: BLE001
        return [], [f"decoder error {e!r}"]
