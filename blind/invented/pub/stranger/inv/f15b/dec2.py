"""f15b STAIRWALK: a strict decoder written from SPEC.md alone."""

WIRES = ["P", "Q"]

GAP = 400


def _events(samples):
    """(first (p, q), [(time, wire, new_level, simultaneous)])."""
    ev = []
    n = len(samples)
    if n == 0:
        return (0, 1), ev
    prev = samples[0] & 3
    first = (prev & 1, (prev >> 1) & 1)
    for i in range(1, n):
        v = samples[i] & 3
        if v != prev:
            ch = v ^ prev
            both = ch == 3
            if ch & 1:
                ev.append((i, 0, v & 1, both))
            if ch & 2:
                ev.append((i, 1, (v >> 1) & 1, both))
            prev = v
    return first, ev


def _message(group, idx, lv0, rest):
    """lv0: [p, q] before the group. Returns (data or None, problems, levels after)."""
    probs = []
    tag = f"message {idx} at sample {group[0][0]}"
    lv = list(lv0)
    for (_, w, nl, _b) in group:
        lv[w] = nl
    if any(e[3] for e in group):
        probs.append(f"{tag}: P and Q change in the same sample")
    if tuple(lv) != tuple(rest):
        probs.append(f"{tag}: wires not back at the first-sample levels after the message")
    exc = []   # (kind, up, cross)
    timing_bad = False
    for j in range(len(group) // 2):
        o, r = group[2 * j], group[2 * j + 1]
        d = r[0] - o[0]
        if 42 <= d <= 58:
            kind = "S"
        elif 138 <= d <= 162:
            kind = "L"
        else:
            probs.append(f"{tag}: dwell {d} at sample {o[0]} in no window")
            kind = None
            timing_bad = True
        if j > 0:
            rs = o[0] - group[2 * j - 1][0]
            if not 42 <= rs <= 58:
                probs.append(f"{tag}: rest {rs} at sample {o[0]} outside 42..58")
                timing_bad = True
        exc.append((kind, o[2] == 1, o[1] != r[1]))
    if len(group) % 2:
        timing_bad = True    # unpaired event: reported by the rest-level check
    if not timing_bad:
        if len(exc) < 2:
            probs.append(f"{tag}: fewer than 2 excursions")
        else:
            if exc[0][0] != "L" or exc[-1][0] != "L":
                probs.append(f"{tag}: first or last excursion is not LONG")
            if any(e[0] != "S" for e in exc[1:-1]):
                probs.append(f"{tag}: a data excursion is not SHORT")
            if not (exc[0][1] and not exc[0][2]):
                probs.append(f"{tag}: OPEN is not an UP PULSE")
            if exc[-1][1]:
                probs.append(f"{tag}: CLOSE is not DOWN")
            nd = len(exc) - 2
            if nd % 4 or not 8 <= nd <= 64:
                probs.append(f"{tag}: {nd} data excursions (need a multiple of 4, 8..64)")
    if probs:
        return None, probs, lv
    syms = [((1 if e[1] else 0) << 1) | (1 if e[2] else 0) for e in exc[1:-1]]
    by = []
    for j in range(0, len(syms), 4):
        s = syms[j:j + 4]
        by.append((s[0] << 6) | (s[1] << 4) | (s[2] << 2) | s[3])
    data, k = by[:-1], by[-1]
    want = (17 * len(data) + sum((i + 1) * b for i, b in enumerate(data))) & 0xFF
    if want != k:
        probs.append(f"{tag}: check byte {k:#04x} != {want:#04x}")
        return None, probs, lv
    return data, probs, lv


def decode(samples):
    msgs, problems = [], []
    try:
        samples = list(samples)
        rest, ev = _events(samples)
        if samples and rest[0] == rest[1]:
            problems.append("first sample has P = Q (not at rest)")
        if not ev:
            return msgs, problems
        tail = len(samples) - ev[-1][0]
        cut = tail < GAP
        if cut:
            problems.append(f"message cut off: only {tail} samples after the last event")
        groups = [[ev[0]]]
        for k in range(1, len(ev)):
            if ev[k][0] - ev[k - 1][0] >= GAP:
                groups.append([])
            groups[-1].append(ev[k])
        lv = list(rest)
        for gi, g in enumerate(groups):
            data, p, lv = _message(g, gi, lv, rest)
            problems.extend(p)
            if gi == len(groups) - 1 and cut:
                continue
            if data is not None:
                msgs.append(data)
    except Exception as e:  # noqa: BLE001
        problems.append(f"decoder could not make sense of input: {e!r}")
    return msgs, problems
