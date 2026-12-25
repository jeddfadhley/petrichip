"""f16a: TESSERA-1. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

One wire, idle low. The bit stream is cut by a 6-word prefix code; each
codeword is one high pulse followed by one low gap whose lengths (in units
T = 50 samples = 1 us) are a cell of a 3 x 2 grid. Frames: SYNC (high 5T,
low 1T), symbols, END (high 4T), then >= 1000 samples low.
"""
import random   # noqa: F401

NAME = "TESSERA-1"
WIRES = ["LINE"]
IDLE = [0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "squeeze", "widen"]

T = 50                                  # samples per unit
JIT = 2.0                               # per-edge jitter, samples
GAP_MIN = 1000                          # receiver: low after END, samples
CODE = {"00": (1, 1), "01": (1, 2), "10": (2, 1),
        "110": (2, 2), "1110": (3, 1), "1111": (3, 2)}
SYM2BITS = {v: k for k, v in CODE.items()}
POLY, INIT = 0x9A7, 0x5A5               # CRC-12
MAXLEN = 14


def crc12(bits, init=INIT, poly=POLY):
    reg = init
    for b in bits:
        fb = (int(b) ^ (reg >> 11)) & 1
        reg = (reg << 1) & 0xFFF
        if fb:
            reg ^= poly
    return reg


def _bits(v, n):
    return format(v, f"0{n}b")


def messages(rng):
    n = rng.randint(8, 16)
    out = [{"chan": 0, "data": []},
           {"chan": 15, "data": [255] * MAXLEN},
           {"chan": rng.randint(0, 15), "data": [0] * rng.randint(1, MAXLEN)}]
    while len(out) < n:
        out.append({"chan": rng.randint(0, 15),
                    "data": [rng.randint(0, 255) for _ in range(rng.randint(0, MAXLEN))]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 4 + 8 * len(msg["data"])


def frame_bits(msg, init=INIT, poly=POLY, lsb_data=False):
    body = _bits(msg["chan"], 4) + _bits(len(msg["data"]), 4)
    sent = body
    for d in msg["data"]:
        body += _bits(d, 8)
        sent += _bits(d, 8)[::-1] if lsb_data else _bits(d, 8)
    return sent + _bits(crc12(body, init, poly), 12)


def to_symbols(bits, pad="0"):
    out, buf = [], ""
    for b in bits:
        buf += b
        if buf in CODE:
            out.append(CODE[buf])
            buf = ""
    while buf:
        buf += pad
        if buf in CODE:
            out.append(CODE[buf])
            buf = ""
        elif len(buf) > 4:
            raise ValueError("unparseable")
    return out


def frame_units(syms, end=True):
    """(level, units) runs of one frame, SYNC through END high."""
    r = [(1, 5), (0, 1)]
    for h, l in syms:
        r += [(1, h), (0, l)]
    if end:
        r.append((1, 4))
    return r


def _render(runs, rng, corner, rate=None):
    """runs: (level, nominal samples) from capture start (first run low).
    Returns samples with rate and per-edge jitter applied."""
    if corner in ("nominal",):
        r = 1.0
    elif corner in ("fast", "squeeze"):
        r = 1 - RATE_TOL
    elif corner in ("slow", "widen"):
        r = 1 + RATE_TOL
    else:
        r = rng.uniform(1 - RATE_TOL, 1 + RATE_TOL)
    if rate is not None:
        r = rate
    edges = []
    t = 0.0
    for idx, (lvl, n) in enumerate(runs[:-1]):
        t += n
        nxt = runs[idx + 1][0]            # level after the edge
        if corner in ("nominal", "fast", "slow"):
            j = 0.0
        elif corner == "squeeze":
            j = JIT if nxt == 1 else -JIT   # rising late, falling early
        elif corner == "widen":
            j = -JIT if nxt == 1 else JIT
        else:
            j = rng.uniform(-JIT, JIT)
        edges.append(int(round(t * r + j)))
    total = int(round((t + runs[-1][1]) * r))
    out = []
    pos, lvl = 0, runs[0][0]
    for e, (nl, _) in zip(edges, runs[1:]):
        out.extend([lvl] * (e - pos))
        pos, lvl = e, nl
    out.extend([lvl] * max(0, total - pos))
    return out


def _capture(frames_units, rng, corner, rate=None, gap_units=None):
    runs = [(0, 1500)]
    for i, fu in enumerate(frames_units):
        for lvl, u in fu:
            runs.append((lvl, u * T))
        if i < len(frames_units) - 1:
            if gap_units is not None:
                g = gap_units * T
            elif corner in ("nominal", "fast", "squeeze"):
                g = 1500
            elif corner in ("slow", "widen"):
                g = 3000
            else:
                g = rng.randint(1500, 3000)
            if runs[-1][0] == 0:          # frame without END: gap extends its low
                runs[-1] = (0, runs[-1][1] + g)
            else:
                runs.append((0, g))
    if runs[-1][0] == 0:
        runs[-1] = (0, runs[-1][1] + 2000)
    else:
        runs.append((0, 2000))
    return _render(runs, rng, corner, rate)


def encode(msgs, rng, corner=None):
    return _capture([frame_units(to_symbols(frame_bits(m))) for m in msgs], rng, corner)


# ------------------------------------------------------------ broken senders

def _broken_crc_init(msgs, rng):
    """CRC register started at 0 instead of 0x5A5."""
    return _capture([frame_units(to_symbols(frame_bits(m, init=0))) for m in msgs], rng, None)


def _broken_lsb_first(msgs, rng):
    """Data bytes shifted out LSB first (CRC computed on the MSB-first values)."""
    return _capture([frame_units(to_symbols(frame_bits(m, lsb_data=True))) for m in msgs], rng, None)


def _broken_no_end(msgs, rng):
    """END pulse forgotten: the last gap runs straight into idle."""
    return _capture([frame_units(to_symbols(frame_bits(m)), end=False) for m in msgs], rng, None)


def _broken_slow_clock(msgs, rng):
    """Sender clock 8 % slow (all durations x 1.08)."""
    return _capture([frame_units(to_symbols(frame_bits(m))) for m in msgs], rng, None, rate=1.08)


def _broken_short_gap(msgs, rng):
    """Frames sent back to back with only 12 T (600 samples) low between them."""
    return _capture([frame_units(to_symbols(frame_bits(m))) for m in msgs], rng, None, gap_units=12)


def _broken_pad_ones(msgs, rng):
    """Last symbol completed with 1 bits instead of 0 bits."""
    return _capture([frame_units(to_symbols(frame_bits(m), pad="1")) for m in msgs], rng, None)


BROKEN = {"crc_init_zero": _broken_crc_init, "lsb_first": _broken_lsb_first,
          "no_end": _broken_no_end, "slow_clock": _broken_slow_clock,
          "short_gap": _broken_short_gap, "pad_ones": _broken_pad_ones}


# ------------------------------------------------------------ strict decoder

def _cls(n):
    """Duration class of a run of n samples: k in 1..5, or None."""
    for k in range(1, 6):
        w = 8 + 2 * k
        if T * k - w <= n <= T * k + w:
            return k
    return None


def _runs(samples):
    out = []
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


def _frame_msg(syms):
    """Symbols of one frame -> (msg, problem)."""
    bits = "".join(SYM2BITS[s] for s in syms)
    if len(bits) < 8:
        return None, "frame too short for its header"
    chan, n = int(bits[0:4], 2), int(bits[4:8], 2)
    if n > MAXLEN:
        return None, f"length field {n} > {MAXLEN}"
    R = 20 + 8 * n
    if len(bits) < R:
        return None, "frame shorter than its length field"
    if to_symbols(bits[:R]) != syms:
        return None, "symbols after the last frame bit are not the exact zero padding"
    if crc12(bits[:R - 12]) != int(bits[R - 12:R], 2):
        return None, "CRC-12 mismatch"
    data = [int(bits[8 + 8 * i:16 + 8 * i], 2) for i in range(n)]
    return {"chan": chan, "data": data}, None


def decode(samples):
    msgs, probs = [], []
    if not samples:
        return [], ["empty capture"]
    r = _runs(samples)
    if r[0][0] != 0:
        return [], ["capture does not start idle (low)"]
    if r[-1][0] != 0 or r[-1][1] < GAP_MIN:
        probs.append("capture cut off: it does not end with >= 1000 idle (low) samples")
    last = len(r) - 1
    i = 1
    pos = r[0][1]
    while i <= last:
        # r[i] is a high run, not the last run (else capture-end error above)
        if i == last:
            break
        start = pos
        if _cls(r[i][1]) != 5:
            probs.append(f"sample {pos}: high run of {r[i][1]} is not a SYNC")
            return msgs, probs
        if i + 1 == last or _cls(r[i + 1][1]) != 1:
            probs.append(f"sample {pos}: low after SYNC is not 1T")
            return msgs, probs
        units = 6
        j = i + 2
        syms = []
        while True:
            if j >= last:
                probs.append("capture cut off inside a frame")
                return msgs, probs
            c = _cls(r[j][1])
            if c in (1, 2, 3):
                if j + 1 >= last:
                    probs.append("capture cut off inside a frame")
                    return msgs, probs
                cl = _cls(r[j + 1][1])
                if cl not in (1, 2):
                    probs.append(f"run {j + 1}: low of {r[j + 1][1]} is not 1T or 2T")
                    return msgs, probs
                syms.append((c, cl))
                units += c + cl
                j += 2
            elif c == 4:
                units += 4
                break
            else:
                probs.append(f"run {j}: high of {r[j][1]} is not 1T-4T")
                return msgs, probs
        D = sum(n for _, n in r[i:j + 1])
        N = units * T
        if j + 1 != last and r[j + 1][1] < GAP_MIN:
            probs.append(f"run {j + 1}: gap of {r[j + 1][1]} after END < 1000")
            return msgs, probs
        if 25 * abs(D - N) > N + 200:
            probs.append(f"frame at sample {start}: duration {D} vs nominal {N}")
            return msgs, probs
        m, p = _frame_msg(syms)
        if p:
            probs.append(f"frame at sample {start}: {p}")
            return msgs, probs
        msgs.append(m)
        pos = start + D + r[j + 1][1]
        i = j + 2
    return msgs, probs
