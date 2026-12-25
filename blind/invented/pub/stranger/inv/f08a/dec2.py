"""f08a (OTQ-4): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit k is wire k.
"""

WIRES = ["A0", "A1", "A2", "P"]


def _edges(samples):
    """List of (index, toggled-bits) for every index i >= 1 where bits 0..3 change."""
    out = []
    n = len(samples)
    if n == 0:
        return out
    prev = samples[0] & 15
    for i in range(1, n):
        x = samples[i] & 15
        if x != prev:
            out.append((i, x ^ prev))
            prev = x
    return out


def _check(digits):
    c = 0
    for v in digits:
        c = (c * 11 + v + 1) % 509
    return c


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001 - must never raise
        return [], ["internal: cannot decode capture (%r)" % (e,)]


def _decode(samples):
    samples = list(samples)
    n = len(samples)
    messages = []
    problems = []
    if n == 0:
        return messages, problems
    if samples[0] & 15:
        problems.append("first sample not all 0")

    edges = _edges(samples)

    # 1. grouping into events: (t, mask, last_edge_index)
    events = []
    k = 0
    ne = len(edges)
    while k < ne:
        t = edges[k][0]
        mask = 0
        last = t
        while k < ne and edges[k][0] <= t + 12:
            idx, bits = edges[k]
            if mask & bits:
                problems.append("event at %d: a wire has two edges in one event" % t)
            mask |= bits
            last = idx
            k += 1
        events.append((t, mask, last))

    # 3. odd masks
    for t, mask, last in events:
        if bin(mask).count("1") not in (1, 3):
            problems.append("event at %d: toggles %d wires (must be 1 or 3)"
                            % (t, bin(mask).count("1")))

    # 2. split into messages
    groups = []
    cur = []
    for j, ev in enumerate(events):
        if cur:
            d = ev[0] - cur[-1][0]
            if 42 <= d <= 58:
                cur.append(ev)
                continue
            if d < 250:
                problems.append("timing: interval %d between events at %d and %d"
                                % (d, cur[-1][0], ev[0]))
            groups.append(cur)
            cur = []
        cur.append(ev)
    if cur:
        groups.append(cur)

    for g in groups:
        t0 = g[0][0]
        ok = True
        # 5. levels after last event
        lt, lmask, llast = g[-1]
        if samples[llast] & 15:
            problems.append("message at %d: wires not all 0 after its last event" % t0)
            ok = False
        # 4. event count
        cnt = len(g)
        if cnt < 8 or cnt > 44 or cnt % 4:
            problems.append("message at %d: %d events (must be 8..44 step 4)" % (t0, cnt))
            continue
        for ev in g:
            if bin(ev[1]).count("1") not in (1, 3):
                ok = False
        # 6. check
        digits = [ev[1] & 7 for ev in g[:-1]]
        data = digits[:-3]
        k0, k1, k2 = digits[-3:]
        if _check(data) != 64 * k0 + 8 * k1 + k2:
            problems.append("message at %d: check mismatch" % t0)
            ok = False
        if ok:
            words = []
            for w in range(0, len(data), 4):
                d0, d1, d2, d3 = data[w:w + 4]
                words.append(512 * d0 + 64 * d1 + 8 * d2 + d3)
            messages.append(words)

    # 7. cut off
    if events and n - events[-1][0] < 250:
        problems.append("capture cut off: %d samples after last event" % (n - events[-1][0]))

    return messages, problems
