"""f02a (HEXPAIR): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is LINE.
"""

WIRES = ["LINE"]

PW_MIN, PW_MAX = 33, 47
GAP_MIN = 3000
MIN_SYM, MAX_SYM = 2, 26


def crc5(symbols):
    c = 31
    for d in symbols:
        for bit in (4, 3, 2, 1, 0):
            f = ((c >> 4) ^ (d >> bit)) & 1
            c = (c << 1) & 31
            if f:
                c ^= 5
    return c


def _k_of(m):
    """k in 1..11 with |m - 100k| <= 4k + 6, or None."""
    if m <= 0:
        return None
    k = (m + 50) // 100
    for kk in (k - 1, k, k + 1):
        if 1 <= kk <= 11 and abs(m - 100 * kk) <= 4 * kk + 6:
            return kk
    return None


def _edges(samples):
    """(first, last, rises, falls) for bit 0; edge index i >= 1."""
    bits = bytes([s & 1 for s in samples])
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
    return bits[0], bits[-1], rises, falls


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001  never raise
        return [], ["internal: cannot decode capture (%r)" % (e,)]


def _decode(samples):
    messages, problems = [], []
    if not samples:
        return messages, problems
    first, last, rises, falls = _edges(samples)
    if first:
        problems.append("E1: LINE high at first sample (not idle at start)")
    if last:
        problems.append("E2: LINE high at last sample (pulse cut off)")

    # Pulse widths: each rising edge to the next falling edge.
    fi = 0
    nf = len(falls)
    for r in rises:
        while fi < nf and falls[fi] <= r:
            fi += 1
        if fi < nf:
            w = falls[fi] - r
            if w < PW_MIN or w > PW_MAX:
                problems.append("E3: pulse at %d width %d outside %d..%d"
                                % (r, w, PW_MIN, PW_MAX))
        # else: cut off, reported as E2

    # Framing.
    open_ = False
    end_t = None            # rising edge of the last END pulse
    prev_t = prev_a = 0
    slot_a = None           # first slot position of the current pair
    pair_codes = []         # decoded symbols (incl. CHECK) of open message
    lead_t = 0
    for r in rises:
        if not open_:
            if end_t is not None and r - end_t < GAP_MIN:
                problems.append("E8: LEAD at %d only %d after END at %d"
                                % (r, r - end_t, end_t))
            open_ = True
            lead_t = r
            prev_t, prev_a = r, 0
            slot_a = None
            pair_codes = []
            end_t = None
            continue
        m = r - prev_t
        k = _k_of(m)
        if k is None:
            problems.append("E4: interval %d at %d fits no window" % (m, r))
            # resync: this edge becomes a new LEAD
            lead_t = r
            prev_t, prev_a = r, 0
            slot_a = None
            pair_codes = []
            continue
        b = prev_a + k - 6
        if b < 0 or b > 5:
            problems.append("E4: position %d outside 0..5 at %d" % (b, r))
            lead_t = r
            prev_t, prev_a = r, 0
            slot_a = None
            pair_codes = []
            continue
        prev_t, prev_a = r, b
        if slot_a is None:
            slot_a = b
            continue
        code = 6 * slot_a + b
        slot_a = None
        if code < 32:
            pair_codes.append(code)
            continue
        if code != 35:
            problems.append("E5: reserved pair code %d at %d" % (code, r))
            open_ = False
            end_t = None
            continue
        # END
        open_ = False
        end_t = r
        n = len(pair_codes)
        if n < MIN_SYM or n > MAX_SYM:
            problems.append("E6: %d symbols before END (message at %d)"
                            % (n, lead_t))
            continue
        msg, check = pair_codes[:-1], pair_codes[-1]
        c = crc5(msg)
        if c != check:
            problems.append("E7: CHECK %d != CRC-5 %d (message at %d)"
                            % (check, c, lead_t))
            continue
        messages.append(msg)
    if open_:
        problems.append("E9: capture ends inside message started at %d" % lead_t)
    return messages, problems
