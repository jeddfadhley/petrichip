"""f17a (SEESAW): a strict decoder written from SPEC.md alone."""
import re

WIRES = ["LINE"]

_RUN = re.compile(b"\x00+|\x01+")


def _check(data):
    c = 0xA5
    for d in data:
        c = (((c << 1) | (c >> 7)) & 0xFF) ^ d
    return c


def _cls(L, H):
    if 15 * H >= 4 * L and 12 * H <= 5 * L:
        return 0
    if 5 * H >= 3 * L and 16 * H <= 15 * L:
        return 1
    if 15 * H >= 16 * L and 3 * H <= 5 * L:
        return 2
    if 5 * H >= 12 * L and 4 * H <= 15 * L:
        return 3
    return None


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], ["undecodable input: %r" % (e,)]


def _decode(samples):
    n = len(samples)
    if n == 0:
        return [], []
    b = bytes([x & 1 for x in samples])
    if b[0]:
        return [], ["LINE high at sample 0"]
    runs = [(m.start(), m.end()) for m in _RUN.finditer(b)]
    # runs alternate LOW, HIGH, ...; run 0 is LOW (leading idle)
    msgs, probs = [], []
    nr = len(runs)
    i = 1
    while i < nr:
        s, e = runs[i]                      # HIGH run: HEADER
        bad = False
        if e == n:
            probs.append("cut off: HEADER at %d reaches end of capture" % s)
            return msgs, probs
        if not 40 <= e - s <= 999:
            probs.append("HEADER at %d: length %d outside 40..999" % (s, e - s))
            bad = True
        i += 1
        cells = []
        while True:
            ls, le = runs[i]                # LOW run (exists: HIGH did not reach end)
            L = le - ls
            if L >= 1000:
                i += 1
                break                       # GAP (may reach end of capture)
            if le == n:
                probs.append("cut off: LOW run at %d reaches end of capture" % ls)
                return msgs, probs
            hs, he = runs[i + 1]
            H = he - hs
            if he == n:
                probs.append("cut off: cell HIGH run at %d reaches end of capture" % hs)
                return msgs, probs
            if L < 40:
                probs.append("cell at %d: LOW run %d under 40" % (ls, L))
                bad = True
            if not 40 <= H <= 999:
                probs.append("cell at %d: HIGH run %d outside 40..999" % (hs, H))
                bad = True
            v = _cls(L, H)
            if v is None:
                probs.append("cell at %d: ratio in no class (LOW %d, HIGH %d)" % (ls, L, H))
                bad = True
                v = 0
            cells.append(v)
            i += 2
        nc = len(cells)
        if nc % 4 or not 8 <= nc <= 68:
            probs.append("message at %d: cell count %d not a multiple of 4 in 8..68" % (s, nc))
            continue
        if bad:
            continue
        by = []
        for k in range(0, nc, 4):
            by.append((cells[k] << 6) | (cells[k + 1] << 4) | (cells[k + 2] << 2) | cells[k + 3])
        data, chk = by[:-1], by[-1]
        want = _check(data)
        if want != chk:
            probs.append("message at %d: CHECK mismatch (got 0x%02X, want 0x%02X)" % (s, chk, want))
            continue
        msgs.append(data)
    return msgs, probs
