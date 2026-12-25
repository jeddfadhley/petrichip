"""f11b (SKEW-PAIR): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is A, bit 1 is B.
Decoding stops at the first error (the spec: "messages decoded before it
may be returned"); exactly one problem is then reported.
"""

WIRES = ["A", "B"]

MIN_GAP = 1000
S_MIN, S_MAX = 570, 1870


def _crc8(data):
    c = 0xFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x31) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def _is(d, k, S):
    return abs(48 * d - 4 * k * S) <= S


def _units(d, S):
    k0 = (12 * d) // S
    for k in (k0 - 1, k0, k0 + 1, k0 + 2):
        if k >= 0 and _is(d, k, S):
            return k
    return None


def _edges(samples):
    """Level of sample 0 (2 bits) and edges (time, wire, new level),
    ordered by time, wire A first at equal times."""
    edges = []
    app = edges.append
    prev = samples[0] & 3
    first = prev
    i = 0
    for v in samples:
        x = v & 3
        if x != prev:
            ch = x ^ prev
            if ch & 1:
                app((i, 0, x & 1))
            if ch & 2:
                app((i, 1, (x >> 1) & 1))
            prev = x
        i += 1
    return first, edges


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001 - must never raise
        return [], ["undecodable input: %r" % (e,)]


def _decode(samples):
    msgs, problems = [], []
    samples = list(samples)
    if not samples:
        return msgs, problems
    first, E = _edges(samples)
    if first != 3:
        problems.append("sample 0 is not idle (A=%d, B=%d)" % (first & 1, first >> 1))
        return msgs, problems
    n_e = len(E)
    i = 0
    last_end = None
    while i < n_e:
        t0 = E[i][0]
        if last_end is not None and t0 - last_end < MIN_GAP:
            problems.append("edge at %d only %d samples after previous message ended at %d (< %d)"
                            % (t0, t0 - last_end, last_end, MIN_GAP))
            return msgs, problems
        # announce
        want = ((0, 0), (1, 0), (0, 1), (1, 1))
        for j in range(4):
            if i + j >= n_e:
                problems.append("message at %d cut off in announce" % t0)
                return msgs, problems
            t, w, lv = E[i + j]
            if (w, lv) != want[j]:
                problems.append("message at %d: announce edge %d at %d is %s %s, expected %s %s"
                                % (t0, j, t, "AB"[w], "rising" if lv else "falling",
                                   "AB"[want[j][0]], "rising" if want[j][1] else "falling"))
                return msgs, problems
        S = E[i + 3][0] - t0
        if not (S_MIN <= S <= S_MAX):
            problems.append("message at %d: S=%d outside %d..%d" % (t0, S, S_MIN, S_MAX))
            return msgs, problems
        for j in range(3):
            d = E[i + j + 1][0] - E[i + j][0]
            if not _is(d, 4, S):
                problems.append("message at %d: announce interval %d (%d samples) is not 4 units (S=%d)"
                                % (t0, j, d, S))
                return msgs, problems
        prev_lead = E[i + 3][0]
        i += 4

        vals = []
        K = None
        while K is None or len(vals) < K:
            c = len(vals)
            if i >= n_e:
                problems.append("message at %d cut off before cell %d" % (t0, c))
                return msgs, problems
            tl, wl, _ = E[i]
            if not _is(tl - prev_lead, 6, S):
                problems.append("message at %d: lead edge of cell %d at %d is %d samples after the "
                                "previous lead, not 6 units (S=%d)" % (t0, c, tl, tl - prev_lead, S))
                return msgs, problems
            if i + 1 >= n_e:
                problems.append("message at %d cut off before lag of cell %d" % (t0, c))
                return msgs, problems
            tg, wg, _ = E[i + 1]
            if wg == wl:
                problems.append("message at %d: cell %d lag edge at %d on the same wire as the lead"
                                % (t0, c, tg))
                return msgs, problems
            L = _units(tg - tl, S)
            if L is None or not 1 <= L <= 4:
                problems.append("message at %d: cell %d lag %d samples is not 1..4 units (S=%d)"
                                % (t0, c, tg - tl, S))
                return msgs, problems
            vals.append(4 * wl + (L - 1))
            prev_lead = tl
            last = tg
            i += 2
            if len(vals) == 2:
                N = (vals[0] << 1) | (vals[1] >> 2)
                K = -(-(12 + 8 * N) // 3)
                if K % 2:
                    K += 1
        last_end = last
        bits = []
        for v in vals:
            bits.extend(((v >> 2) & 1, (v >> 1) & 1, v & 1))

        def field(pos, n):
            x = 0
            for b in bits[pos:pos + n]:
                x = (x << 1) | b
            return x

        N = field(0, 4)
        data = [field(4 + 8 * k, 8) for k in range(N)]
        C = field(4 + 8 * N, 8)
        if any(bits[12 + 8 * N:]):
            problems.append("message at %d: a padding bit is 1" % t0)
            return msgs, problems
        want_c = _crc8([N] + data)
        if C != want_c:
            problems.append("message at %d: check 0x%02X differs from CRC 0x%02X" % (t0, C, want_c))
            return msgs, problems
        msgs.append({"data": data})
    return msgs, problems
