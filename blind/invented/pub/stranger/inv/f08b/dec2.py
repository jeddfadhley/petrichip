"""f08b (SWL-4): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit k is wire k.
"""

WIRES = ["STB", "D0", "D1", "D2"]


def _check(data):
    c = 0xA5
    for b in data:
        c = ((c << 1) | (c >> 7)) & 0xFF
        c ^= b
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
    if samples[-1] & 15:
        problems.append("last sample not all 0")

    rises = []       # indices of STB rising edges
    falls = []       # indices of STB falling edges
    dedges = []      # indices of data-wire edges
    prev = samples[0] & 15
    for i in range(1, n):
        x = samples[i] & 15
        if x != prev:
            ch = x ^ prev
            if ch & 1:
                if x & 1:
                    rises.append(i)
                else:
                    falls.append(i)
            if ch & 14:
                dedges.append(i)
            prev = x

    # 1. pair each rise with the next fall
    pulses = []      # (r, f or None)
    fi = 0
    nf = len(falls)
    for r in rises:
        while fi < nf and falls[fi] <= r:
            fi += 1
        if fi < nf:
            pulses.append((r, falls[fi]))
            fi += 1
        else:
            pulses.append((r, None))

    # 4. keep-out windows
    di = 0
    nd = len(dedges)
    for r, f in pulses:
        lo = r - 12
        hi = (f + 12) if f is not None else n
        while di < nd and dedges[di] < lo:
            di += 1
        j = di
        while j < nd and dedges[j] <= hi:
            problems.append("setup/hold: data edge at %d inside keep-out of pulse at %d"
                            % (dedges[j], r))
            j += 1

    # 1, 2. widths -> nibbles
    nibs = []        # (r, f, nibble or None)
    for r, f in pulses:
        if f is None:
            problems.append("pulse at %d cut off (no fall in capture)" % r)
            nibs.append((r, f, None))
            continue
        w = f - r
        if 33 <= w <= 47:
            hi = 0
        elif 71 <= w <= 89:
            hi = 8
        else:
            problems.append("timing: pulse at %d width %d" % (r, w))
            nibs.append((r, f, None))
            continue
        nibs.append((r, f, hi | ((samples[r] >> 1) & 7)))

    # 3. split into messages
    groups = []
    cur = []
    for p in nibs:
        if cur:
            pf = cur[-1][1]
            if pf is None:
                groups.append(cur)
                cur = []
            else:
                L = p[0] - pf
                if not 52 <= L <= 68:
                    if L < 250:
                        problems.append("timing: low time %d before pulse at %d" % (L, p[0]))
                    groups.append(cur)
                    cur = []
        cur.append(p)
    if cur:
        groups.append(cur)

    for g in groups:
        r0 = g[0][0]
        cnt = len(g)
        # 5. pulse count
        if cnt < 4 or cnt > 34 or cnt % 2:
            problems.append("message at %d: %d pulses (must be 4..34, even)" % (r0, cnt))
            continue
        if any(p[2] is None for p in g):
            continue
        nb = [p[2] for p in g]
        byts = [16 * nb[i] + nb[i + 1] for i in range(0, cnt, 2)]
        data, chk = byts[:-1], byts[-1]
        # 6. check
        if _check(data) != chk:
            problems.append("message at %d: check byte mismatch" % r0)
            continue
        messages.append(data)

    # 7. cut off after last fall
    if pulses and pulses[-1][1] is not None and n - pulses[-1][1] < 250:
        problems.append("message cut off: %d samples after last fall" % (n - pulses[-1][1]))

    return messages, problems
