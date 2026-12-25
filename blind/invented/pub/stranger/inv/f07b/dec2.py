"""f07b (SEESAW): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 = A, bit 1 = B.
"""
from itertools import compress
from operator import ne

WIRES = ["A", "B"]


def _crc8(data):
    c = 0xFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x1D) if c & 0x80 else (c << 1)
            c &= 0xFF
    return c


def _edges(samples):
    """List of (t, wire) sorted by t, then wire 0 before wire 1."""
    n = len(samples)
    if n < 2:
        return []
    cand = compress(range(1, n), map(ne, samples[1:], samples[:-1]))
    out = []
    for t in cand:
        x = (samples[t] ^ samples[t - 1]) & 3
        if x & 1:
            out.append((t, 0))
        if x & 2:
            out.append((t, 1))
    return out


def decode(samples):
    """(messages, problems); never raises."""
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"cannot decode capture: {e!r}"]


def _decode(samples):
    samples = list(samples)
    problems = []
    messages = []
    if not samples:
        return messages, problems
    if samples[0] & 3:
        problems.append("error 1: sample 0 does not have A=0 and B=0")
    if samples[-1] & 3:
        problems.append("error 1: last sample does not have A=0 and B=0")
    edges = _edges(samples)
    if not edges:
        return messages, problems

    # Split into frames; an error-2 pair (always within one frame) spoils that frame.
    frames = []
    cur = [edges[0]]
    bad = False
    for a, b in zip(edges, edges[1:]):
        d = b[0] - a[0]
        if d <= 150:
            if d < 30:
                problems.append(f"error 2: edges at {a[0]} and {b[0]} only {d} samples apart")
                bad = True
            cur.append(b)
        else:
            if d < 500:
                problems.append(f"error 3: gap of {d} samples between frames ({a[0]}..{b[0]})")
            frames.append((cur, bad))
            cur = [b]
            bad = False
    frames.append((cur, bad))

    level = [samples[0] & 1, (samples[0] >> 1) & 1]   # carried across frames
    for fe, bad in frames:
        start = fe[0][0]
        ok = not bad
        bursts = []          # [wire, count, level of that wire after the burst]
        for _t, w in fe:
            level[w] ^= 1
            if bursts and bursts[-1][0] == w:
                bursts[-1][1] += 1
                bursts[-1][2] = level[w]
            else:
                bursts.append([w, 1, level[w]])
        if bursts[0][0] != 0:
            problems.append(f"error 4: frame at {start}: first burst on wire B")
            ok = False
        j = None
        for i, bu in enumerate(bursts):
            if bu[1] >= 5:
                j = i
                break
        if j is None:
            problems.append(f"error 5: frame at {start}: no burst of count >= 5")
            continue
        why = []
        if j + 1 >= len(bursts):
            why.append("burst j+1 missing")
        for k in (j, j + 1):
            if k < len(bursts):
                if bursts[k][1] not in (5, 6):
                    why.append(f"end burst count {bursts[k][1]}")
                if bursts[k][2] != 0:
                    why.append("end burst leaves its wire at 1")
        if len(bursts) > j + 2:
            why.append(f"{len(bursts) - j - 2} burst(s) after the end bursts")
        if why:
            problems.append(f"error 6: frame at {start}: bad end bursts: " + ", ".join(why))
            ok = False
        digits = [bu[1] - 1 for bu in bursts[:j]]
        D = len(digits)
        if D < 6 or D > 62 or (D - 2) % 4:
            problems.append(f"error 7: frame at {start}: bad length D={D}")
            continue
        T = 4 * digits[0] + digits[1]
        by = []
        for k in range(2, D, 4):
            a, b, c, d = digits[k:k + 4]
            by.append(64 * a + 16 * b + 4 * c + d)
        data, C = by[:-1], by[-1]
        want = _crc8([T] + data)
        if C != want:
            problems.append(f"error 8: frame at {start}: C 0x{C:02X} != CRC 0x{want:02X}")
            continue
        if ok:
            messages.append({"tag": T, "data": data})
    return messages, problems
