"""f02b (RATIOSTROBE): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is STB, bit 1 is DAT.
"""
from bisect import bisect_left

WIRES = ["STB", "DAT"]

T_MIN, T_MAX = 530, 670
PW_MIN, PW_MAX = 31, 49
GAP_MIN = 2000


def check_value(h, words):
    c = 0x5A3
    for x in [h] + list(words):
        c = (((c << 5) | (c >> 7)) & 0xFFF) ^ x
    return c


def _digit(d, T):
    """k in 0..7 with 4*|10d - (k+1)T| <= T, or None."""
    for k in range(8):
        if 4 * abs(10 * d - (k + 1) * T) <= T:
            return k
    return None


def _edges(bits):
    rises, falls = [], []
    find = bits.find
    p = find(b"\x00\x01")
    while p >= 0:
        rises.append(p + 1)
        p = find(b"\x00\x01", p + 1)
    p = find(b"\x01\x00")
    while p >= 0:
        falls.append(p + 1)
        p = find(b"\x01\x00", p + 1)
    return rises, falls


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001  never raise
        return [], ["internal: cannot decode capture (%r)" % (e,)]


def _decode(samples):
    messages, problems = [], []
    if not samples:
        return messages, problems
    stb = bytes([s & 1 for s in samples])
    dat = bytes([(s >> 1) & 1 for s in samples])
    n_samples = len(samples)
    if stb[0] or dat[0]:
        problems.append("E1: STB/DAT high at first sample")
    if stb[-1] or dat[-1]:
        problems.append("E1: STB/DAT high at last sample (cut off)")

    s_r, s_f = _edges(stb)
    sedges = sorted(s_r + s_f)
    srise = set(s_r)
    d_r, d_f = _edges(dat)

    # DAT pulse: rising edge -> next falling edge (None if cut off).
    dfall = []
    fi, nf = 0, len(d_f)
    for r in d_r:
        while fi < nf and d_f[fi] <= r:
            fi += 1
        if fi < nf:
            f = d_f[fi]
            dfall.append(f)
            w = f - r
            if w < PW_MIN or w > PW_MAX:
                problems.append("E2: DAT pulse at %d width %d outside %d..%d"
                                % (r, w, PW_MIN, PW_MAX))
        else:
            dfall.append(None)

    used = [False] * len(d_r)   # DAT rising edges that lie in some slot

    def slot(a, b):
        """Decode the slot [a, b). Returns digit or None (problem logged)."""
        T = b - a
        ok = True
        if T < T_MIN or T > T_MAX:
            problems.append("E3: slot at %d length %d outside %d..%d"
                            % (a, T, T_MIN, T_MAX))
            ok = False
        i = bisect_left(d_r, a)
        j = bisect_left(d_r, b)
        for x in range(i, j):
            used[x] = True
        if j - i != 1:
            problems.append("E4: slot at %d has %d DAT rising edges"
                            % (a, j - i))
            return None
        r = d_r[i]
        f = dfall[i]
        if f is None or f >= b:
            problems.append("E4: DAT pulse at %d does not end inside its slot"
                            % r)
            ok = False
        k = _digit(r - a, T)
        if k is None:
            problems.append("E4: DAT position %d in slot at %d (T=%d) fits no digit"
                            % (r - a, a, T))
            return None
        return k if ok else k   # digit still usable for framing

    ne = len(sedges)
    i = 0
    prev_end = None
    while i < ne:
        e0 = sedges[i]
        if e0 not in srise:
            problems.append("E4: frame start at %d is not a rising STB edge" % e0)
        if prev_end is not None and e0 - prev_end < GAP_MIN:
            problems.append("E6: frame at %d only %d after previous frame end"
                            % (e0, e0 - prev_end))
        if i + 1 >= ne:
            problems.append("E8: capture ends inside frame started at %d" % e0)
            # mark DAT rises in the open partial slot as inside the frame
            a = bisect_left(d_r, e0)
            for x in range(a, len(d_r)):
                used[x] = True
            prev_end = None
            i = ne
            break
        h = slot(sedges[i], sedges[i + 1])
        if h is None:
            # D unknown: resync at the next STB edge preceded by a gap
            # of at least GAP_MIN (a plausible new frame start).
            j = i + 1
            while j + 1 < ne and sedges[j + 1] - sedges[j] < GAP_MIN:
                j += 1
            # edges i..j are treated as one damaged frame
            a = bisect_left(d_r, e0)
            bb = bisect_left(d_r, sedges[j])
            for x in range(a, bb):
                used[x] = True
            prev_end = sedges[j]
            i = j + 1
            continue
        n = h + 1
        D = 4 * n + 5
        if i + D >= ne:
            problems.append("E8: capture ends inside frame started at %d "
                            "(%d of %d STB edges)" % (e0, ne - i, D + 1))
            for j in range(i + 1, ne - 1):
                slot(sedges[j], sedges[j + 1])
            a = bisect_left(d_r, sedges[ne - 1])
            for x in range(a, len(d_r)):
                used[x] = True
            i = ne
            break
        digits = [h]
        good = True
        for j in range(i + 1, i + D):
            k = slot(sedges[j], sedges[j + 1])
            if k is None:
                good = False
                k = 0
            digits.append(k)
        words = []
        for w in range(n + 1):
            d0, d1, d2, d3 = digits[1 + 4 * w: 5 + 4 * w]
            words.append(512 * d0 + 64 * d1 + 8 * d2 + d3)
        payload, chk = words[:n], words[n]
        if good:
            c = check_value(h, payload)
            if c != chk:
                problems.append("E7: CHECK %d != computed %d (frame at %d)"
                                % (chk, c, e0))
            else:
                messages.append(payload)
        prev_end = sedges[i + D]
        i = i + D + 1

    for x, u in enumerate(used):
        if not u:
            problems.append("E5: DAT rising edge at %d outside every frame"
                            % d_r[x])
    del n_samples
    return messages, problems
