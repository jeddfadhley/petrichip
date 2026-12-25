"""f07a (TRITOGGLE): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 = P, bit 1 = Q.
"""
from itertools import compress
from operator import ne

WIRES = ["P", "Q"]


def _crc8(data):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x31) if c & 0x80 else (c << 1)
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


def _events(edges):
    """Events as (time, kind, mask): kind 0=P, 1=Q, 2=B; mask = wires toggled."""
    ev = []
    i = 0
    n = len(edges)
    while i < n:
        t, w = edges[i]
        if i + 1 < n:
            t2, w2 = edges[i + 1]
            if w2 != w and t2 - t <= 20:
                ev.append((t, 2, 3))
                i += 2
                continue
        ev.append((t, w, 1 << w))
        i += 1
    return ev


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
        problems.append("error 1: sample 0 does not have P=0 and Q=0")
    if samples[-1] & 3:
        problems.append("error 1: last sample does not have P=0 and Q=0")
    events = _events(_edges(samples))
    if not events:
        return messages, problems

    # Split into frames; an error-2 pair (always within one frame) spoils that frame.
    frames = []
    cur = [events[0]]
    bad = False
    for a, b in zip(events, events[1:]):
        d = b[0] - a[0]
        if d <= 200:
            if d < 40:
                problems.append(f"error 2: events at {a[0]} and {b[0]} only {d} samples apart")
                bad = True
            cur.append(b)
        else:
            if d < 500:
                problems.append(f"error 3: gap of {d} samples between frames ({a[0]}..{b[0]})")
            frames.append((cur, bad))
            cur = [b]
            bad = False
    frames.append((cur, bad))

    level = samples[0] & 3          # wire levels before the current frame
    for evs, bad in frames:
        start = evs[0][0]
        ok = not bad
        trits = [e[1] for e in evs]
        end_level = level
        for e in evs:
            end_level ^= e[2]
        endpos = None
        for i in range(0, len(trits) - 1, 2):
            if trits[i] == 2 and trits[i + 1] == 2:
                endpos = i
                break
        if endpos is None:
            problems.append(f"error 4: frame at {start}: no end mark at an even position")
            level = end_level
            continue
        L = level
        for e in evs[:endpos + 2]:
            L ^= e[2]
        level = end_level
        after = evs[endpos + 2:]
        if L == 0:
            if after:
                problems.append(f"error 5: frame at {start}: {len(after)} event(s) after the end mark"
                                " with levels (0,0)")
                ok = False
        elif len(after) != 1 or after[0][2] != L:
            problems.append(f"error 5: frame at {start}: homing event wrong or missing (levels "
                            f"P={L & 1} Q={L >> 1}, {len(after)} event(s) after the end mark)")
            ok = False
        K = endpos // 2
        bits = []
        for k in range(K):
            v = 3 * trits[2 * k] + trits[2 * k + 1]
            bits += ((v >> 2) & 1, (v >> 1) & 1, v & 1)
        m = len(bits) // 8
        r = len(bits) - 8 * m
        if r > 2 or m < 2 or m > 17:
            problems.append(f"error 6: frame at {start}: bad length ({3 * K} bits: m={m}, r={r})")
            continue
        if any(bits[8 * m:]):
            problems.append(f"error 7: frame at {start}: left-over bits not 0")
            continue
        by = []
        for k in range(m):
            v = 0
            for b in bits[8 * k:8 * k + 8]:
                v = (v << 1) | b
            by.append(v)
        msg, c = by[:-1], by[-1]
        want = _crc8(msg)
        if c != want:
            problems.append(f"error 8: frame at {start}: C 0x{c:02X} != CRC 0x{want:02X}")
            continue
        if ok:
            messages.append(msg)
    return messages, problems
