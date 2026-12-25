"""f15a TURNSTILE: a strict decoder written from SPEC.md alone."""

WIRES = ["LINE"]

GAP = 400


def _edges(samples):
    """(first_level, [(time, new_level)]) for bit 0."""
    edges = []
    n = len(samples)
    if n == 0:
        return 0, edges
    prev = samples[0] & 1
    first = prev
    for i in range(1, n):
        v = samples[i] & 1
        if v != prev:
            edges.append((i, v))
            prev = v
    return first, edges


def _cls(iv):
    if 42 <= iv <= 58:
        return "T"
    if 90 <= iv <= 110:
        return "A"
    if 138 <= iv <= 162:
        return "B"
    return None


def _check(data):
    c = 0x5A
    for b in data:
        c = ((c << 1) | (c >> 7)) & 0xFF
        c ^= b
    return c


def _message(group, idx):
    """Returns (data bytes or None, [problems])."""
    probs = []
    tag = f"message {idx} at sample {group[0][0]}"
    if group[0][1] != 1:
        probs.append(f"{tag}: START edge is not a rise")
    if len(group) % 2:
        probs.append(f"{tag}: odd number of edges ({len(group)}), does not end low")
    syms = []
    prev_c = None
    bad_iv = False
    for k in range(1, len(group)):
        t, lvl = group[k]
        iv = t - group[k - 1][0]
        c = _cls(iv)
        if c is None:
            probs.append(f"{tag}: interval {iv} at sample {t} in no window")
            bad_iv = True
            prev_c = None
            continue
        if c == "T":
            if prev_c == "T":
                probs.append(f"{tag}: two consecutive T intervals at sample {t}")
        else:
            syms.append((lvl << 1) | (1 if c == "B" else 0))
        prev_c = c
    nd = len(syms)
    if not bad_iv and (nd % 4 or not 8 <= nd <= 64):
        probs.append(f"{tag}: {nd} data edges (need a multiple of 4, 8..64)")
    if probs:
        return None, probs
    by = []
    for j in range(0, nd, 4):
        s = syms[j:j + 4]
        by.append((s[0] << 6) | (s[1] << 4) | (s[2] << 2) | s[3])
    data, k = by[:-1], by[-1]
    if _check(data) != k:
        probs.append(f"{tag}: check byte {k:#04x} != {_check(data):#04x}")
        return None, probs
    return data, probs


def decode(samples):
    msgs, problems = [], []
    try:
        samples = list(samples)
        first, edges = _edges(samples)
        if samples and first == 1:
            problems.append("first sample has LINE = 1")
        if not edges:
            return msgs, problems
        tail = len(samples) - edges[-1][0]
        cut = tail < GAP
        if cut:
            problems.append(f"message cut off: only {tail} samples after the last edge")
        groups = [[edges[0]]]
        for k in range(1, len(edges)):
            if edges[k][0] - edges[k - 1][0] >= GAP:
                groups.append([])
            groups[-1].append(edges[k])
        for gi, g in enumerate(groups):
            data, p = _message(g, gi)
            problems.extend(p)
            if gi == len(groups) - 1 and cut:
                continue
            if data is not None:
                msgs.append(data)
    except Exception as e:  # noqa: BLE001
        problems.append(f"decoder could not make sense of input: {e!r}")
    return msgs, problems
