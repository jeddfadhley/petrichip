"""f13b: WEAVE-8. Two wires, CLK and DAT; DAT is sampled at every CLK edge
(rising and falling). A frame is a header codeword (byte count) followed by
the message's nibbles as [8,4,4] codewords, transmitted bit-interleaved so a
burst of up to 2N wrong DAT bits costs each codeword at most one bit, which
is corrected; any codeword with two wrong bits is rejected.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 CLK, bit 1 DAT.
"""
import bisect
import random   # noqa: F401

NAME = "WEAVE-8"
WIRES = ["CLK", "DAT"]
IDLE = [0, 0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "fast_jitter", "slow_jitter"]

HALF = 50                     # samples between CLK edges
CLK_WIN = (38, 62)
GAP_MIN = 150                 # receiver: CLK quiet >= this ends a frame
GAP_NOM, GAP_MIN_SEND = 500, 300
GUARD = 10                    # no DAT edge within 10 samples of a CLK edge
JIT = 2

LABEL = {0: 0b1110, 1: 0b1101, 2: 0b1011, 3: 0b0111}   # n3, n2, n1, n0


# ------------------------------------------------------------ code
def checks(n):
    """4 check bits p3..p0 of nibble n (n3..n0)."""
    nb = [n >> 3 & 1, n >> 2 & 1, n >> 1 & 1, n & 1]
    p = 0
    for i, b in enumerate(nb):
        if b:
            p ^= LABEL[i]
    return p


def cw(n):
    """8-bit codeword, transmitted MSB first: n3 n2 n1 n0 p3 p2 p1 p0."""
    return (n << 4) | checks(n)


def dec_cw(w):
    """-> nibble or None (uncorrectable)."""
    n, p = w >> 4, w & 15
    s = p ^ checks(n)
    if s == 0 or s in (1, 2, 4, 8):
        return n
    for i, lab in LABEL.items():
        if s == lab:
            return n ^ (1 << (3 - i))
    return None


def frame_bits(msg, interleave=True, hdr=None):
    N = len(msg)
    bits = []
    h = cw(N - 1 if hdr is None else hdr)
    bits += [h >> (7 - j) & 1 for j in range(8)]
    words = []
    for v in msg:
        words += [cw(v >> 4), cw(v & 15)]
    if interleave:
        for j in range(8):
            for w in words:
                bits.append(w >> (7 - j) & 1)
    else:
        for w in words:
            bits += [w >> (7 - j) & 1 for j in range(8)]
    return bits


# ------------------------------------------------------------ messages
def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [255] * 16, [0x5C], [0] * 16]
    while len(out) < n:
        k = rng.choice([1, 2, rng.randint(1, 16), 16])
        out.append([rng.randint(0, 255) for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


# ------------------------------------------------------------ encoder
def _events(msgs, gapf, bitsf, half, dat_off):
    """Nominal events (time, wire) toggles, starting after the lead."""
    ev = []
    t = 0.0
    clk = dat = 0
    for mi, m in enumerate(msgs):
        bits = bitsf(m)
        for k, b in enumerate(bits):
            tk = t + k * half
            if b != dat:
                ev.append((tk - dat_off, 1))
                dat = b
            ev.append((tk, 0))
            clk ^= 1
        tl = t + (len(bits) - 1) * half
        if dat:
            ev.append((tl + 25, 1))
            dat = 0
        if clk:                        # odd edge count (broken senders only)
            ev.append((tl + half, 0))
            clk = 0
            tl += half
        t = tl + gapf(mi)
    return ev, t


def encode(msgs, rng, corner=None, bitsf=None, half=HALF, dat_off=25, rate=None):
    bitsf = bitsf or frame_bits
    if corner is None:
        r = 1 + rng.uniform(-RATE_TOL, RATE_TOL) if rate is None else rate
        gapf = lambda i: rng.randint(GAP_MIN_SEND, 1500)    # noqa: E731
        jf = lambda i: rng.randint(-JIT, JIT)               # noqa: E731
    else:
        r = {"nominal": 1.0, "fast": 1 - RATE_TOL, "slow": 1 + RATE_TOL,
             "fast_jitter": 1 - RATE_TOL, "slow_jitter": 1 + RATE_TOL}[corner]
        g = GAP_NOM if corner == "nominal" else GAP_MIN_SEND
        gapf = lambda i: g                                  # noqa: E731
        if corner.endswith("jitter"):
            # CLK edges and DAT edges pushed towards each other
            sg = 1 if corner.startswith("fast") else -1
            jf = lambda w: (sg * JIT if w == 0 else -sg * JIT)   # noqa: E731
        else:
            jf = lambda w: 0                                # noqa: E731
    ev, tend = _events(msgs, gapf, bitsf, half, dat_off)
    lead = 1200
    pos = {0: [], 1: []}
    for t, w in ev:
        j = jf(w) if corner else jf(0)
        pos[w].append(lead + int(round(t * r)) + j)
    total = lead + int(round(tend * r)) + 1200
    s = [0] * total
    for w in (0, 1):
        p = sorted(pos[w])
        for a, b in zip(p[0::2], p[1::2]):
            for i in range(a, b):
                s[i] |= 1 << w
    return s


# ------------------------------------------------------------ broken senders
def _broken_dat_on_edge(msgs, rng):
    """DAT updated 4 samples after the CLK edge that samples it (hold violation)."""
    return encode(msgs, rng, dat_off=-4)


def _broken_no_interleave(msgs, rng):
    """Codewords sent one after another, not interleaved."""
    return encode(msgs, rng, bitsf=lambda m: frame_bits(m, interleave=False))


def _broken_fast_clock(msgs, rng):
    """CLK half period 0.68 us instead of 1 us."""
    return encode(msgs, rng, half=34, dat_off=17)


def _broken_header_count(msgs, rng):
    """Header carries N instead of N-1."""
    return encode(msgs, rng, bitsf=lambda m: frame_bits(m, hdr=len(m) % 16))


BROKEN = {"dat_on_clock_edge": _broken_dat_on_edge, "no_interleave": _broken_no_interleave,
          "fast_clock": _broken_fast_clock, "header_count_n": _broken_header_count}


# ------------------------------------------------------------ decoder
def decode(samples):
    msgs, probs = [], []
    L = len(samples)
    if L == 0:
        return [], []
    if samples[0] & 3:
        return [], ["capture does not begin idle"]
    if samples[-1] & 3:
        probs.append("capture does not end idle: cut off")
    clk, dat = [], []
    prev = 0
    for i, s in enumerate(samples):
        if s != prev:
            x = s ^ prev
            if x & 1:
                clk.append(i)
            if x & 2:
                dat.append(i)
            prev = s
    for u in dat:
        j = bisect.bisect_left(clk, u - GUARD)
        if j < len(clk) and clk[j] <= u + GUARD:
            probs.append(f"DAT edge at {u} within {GUARD} of CLK edge at {clk[j]}")
            break
    if clk and L - clk[-1] < GAP_MIN:
        probs.append("last CLK edge less than 150 samples before the end: cut off")
    frames, cur = [], []
    for k, t in enumerate(clk):
        if k:
            d = t - clk[k - 1]
            if d < CLK_WIN[0] or CLK_WIN[1] < d < GAP_MIN:
                probs.append(f"CLK edge spacing {d} at {t}")
                return msgs, probs
            if d >= GAP_MIN:
                frames.append(cur)
                cur = []
        cur.append(t)
    if cur:
        frames.append(cur)
    for fr in frames:
        bits = [samples[t] >> 1 & 1 for t in fr]
        E = len(bits)
        if E < 8:
            probs.append(f"frame of {E} bits")
            return msgs, probs
        h = dec_cw(int("".join(map(str, bits[:8])), 2))
        if h is None:
            probs.append("header codeword uncorrectable")
            return msgs, probs
        N = h + 1
        if E != 8 + 16 * N:
            probs.append(f"frame of {E} bits, header says {8 + 16 * N}")
            return msgs, probs
        data = bits[8:]
        W = 2 * N
        nib = []
        for m in range(W):
            w = 0
            for j in range(8):
                w = (w << 1) | data[j * W + m]
            n = dec_cw(w)
            if n is None:
                probs.append("data codeword uncorrectable")
                return msgs, probs
            nib.append(n)
        msgs.append([nib[2 * i] << 4 | nib[2 * i + 1] for i in range(N)])
    return msgs, probs
