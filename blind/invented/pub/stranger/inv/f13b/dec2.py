"""f13b (WEAVE-8): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is CLK, bit 1 is DAT.
"""
from bisect import bisect_left
from itertools import groupby

WIRES = ["CLK", "DAT"]

_FLIP = {0b1110: 3, 0b1101: 2, 0b1011: 1, 0b0111: 0}  # syndrome -> nibble bit index


def _nibble(bits):
    """bits: 8 ints in order n3 n2 n1 n0 p3 p2 p1 p0 -> nibble or None."""
    n3, n2, n1, n0, p3, p2, p1, p0 = bits
    s3 = (n3 ^ n2 ^ n1) ^ p3
    s2 = (n3 ^ n2 ^ n0) ^ p2
    s1 = (n3 ^ n1 ^ n0) ^ p1
    s0 = (n2 ^ n1 ^ n0) ^ p0
    S = (s3 << 3) | (s2 << 2) | (s1 << 1) | s0
    n = (n3 << 3) | (n2 << 2) | (n1 << 1) | n0
    if S in (0, 8, 4, 2, 1):
        return n
    if S in _FLIP:
        return n ^ (1 << _FLIP[S])
    return None


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"internal error: {e!r}"]


def _decode(samples):
    msgs, probs = [], []
    L = len(samples)
    if L == 0:
        return [], ["empty capture: no first sample (not idle at start)"]
    clk_e, dat_e = [], []      # edge indices
    clk_lv = []                # DAT level at each CLK edge
    idx = 0
    prev = None
    for v, g in groupby(samples, key=lambda x: int(x) & 3):
        if prev is not None:
            ch = v ^ prev
            if ch & 1:
                clk_e.append(idx)
                clk_lv.append((v >> 1) & 1)
            if ch & 2:
                dat_e.append(idx)
        else:
            if v != 0:
                probs.append(f"first sample CLK={v & 1} DAT={(v >> 1) & 1}: not idle at start")
        prev = v
        idx += sum(1 for _ in g)
    if prev & 3:
        probs.append(f"last sample CLK={prev & 1} DAT={(prev >> 1) & 1}: cut off")
    if clk_e and L - clk_e[-1] < 150:
        probs.append(f"only {L - clk_e[-1]} samples after the last CLK edge (< 150): cut off")

    # setup/hold: any DAT edge within 10 of any CLK edge
    nviol = 0
    for u in dat_e:
        k = bisect_left(clk_e, u - 10)
        if k < len(clk_e) and clk_e[k] <= u + 10:
            nviol += 1
            if nviol <= 20:
                probs.append(f"DAT edge at {u} within 10 samples of CLK edge at {clk_e[k]}")
    if nviol > 20:
        probs.append(f"... {nviol - 20} more setup/hold violations")

    # frames
    frames = []
    cur = []
    for k, t in enumerate(clk_e):
        if k > 0:
            d = t - clk_e[k - 1]
            if d >= 150:
                frames.append(cur)
                cur = []
            elif not 38 <= d <= 62:
                probs.append(f"CLK edge spacing {d} at {t} (not 38..62 nor >= 150)")
        cur.append(clk_lv[k])
    if cur:
        frames.append(cur)

    for fi, bits in enumerate(frames):
        E = len(bits)
        if E < 8:
            probs.append(f"frame {fi}: only {E} edges (< 8)")
            continue
        h = _nibble(bits[0:8])
        if h is None:
            probs.append(f"frame {fi}: uncorrectable header codeword")
            continue
        N = h + 1
        if E != 8 + 16 * N:
            probs.append(f"frame {fi}: {E} edges, header N={N} needs {8 + 16 * N}")
            continue
        W = 2 * N
        data = bits[8:]
        nibs = []
        ok = True
        for m in range(W):
            cw = [data[(j - 1) * W + m] for j in range(1, 9)]
            n = _nibble(cw)
            if n is None:
                probs.append(f"frame {fi}: uncorrectable data codeword W({m})")
                ok = False
            nibs.append(n)
        if ok:
            msgs.append([16 * nibs[2 * i] + nibs[2 * i + 1] for i in range(N)])
    return msgs, probs
