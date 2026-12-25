"""f06a (TALLY): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 = CLK, bit 1 = DAT.
Standard library only. Works on edge lists.
"""
from bisect import bisect_left, bisect_right

WIRES = ["CLK", "DAT"]              # as SPEC.md names them, in order


def _edges(samples):
    """Return (clk_edges, dat_edges): lists of indices where the wire changes."""
    clk = []
    dat = []
    n = len(samples)
    if n == 0:
        return clk, dat
    prev = samples[0] & 3
    i = 0
    # fast path skipping long constant stretches
    for i in range(1, n):
        v = samples[i] & 3
        if v != prev:
            x = v ^ prev
            if x & 1:
                clk.append(i)
            if x & 2:
                dat.append(i)
            prev = v
    return clk, dat


def _check(msg_bytes):
    c = 0x5A
    for b in msg_bytes:
        c = (((c << 1) | (c >> 7)) & 0xFF) ^ b
    return c


def _decode(samples):
    problems = []
    messages = []
    n = len(samples)
    if n == 0:
        return messages, problems
    samples = [int(s) for s in samples] if not isinstance(samples, list) else samples
    first = samples[0] & 3
    last = samples[-1] & 3
    if first != 0:
        problems.append("error 1: first sample does not have CLK=0 and DAT=0 (got CLK=%d DAT=%d)"
                        % (first & 1, first >> 1))
    if last != 0:
        problems.append("error 1: last sample does not have CLK=0 and DAT=0 (got CLK=%d DAT=%d)"
                        % (last & 1, last >> 1))

    clk, dat = _edges(samples)

    # Groups: each is dict(bursts=[[npulses, d, first_rise]], bad=bool, end_ok)
    groups = []
    edge_group = [0] * len(clk)    # group id per CLK edge

    def new_group():
        groups.append({"bursts": [], "bad": False, "start": None})
        return len(groups) - 1

    gid = -1
    k = 0
    m = len(clk)
    if (samples[0] & 1) == 1:
        # Capture begins with CLK high: partial pulse, not measurable.
        gid = new_group()
        groups[gid]["bad"] = True
        if m > 0:
            edge_group[0] = gid
            prev_fall = clk[0]
            k = 1
        else:
            prev_fall = None
    else:
        prev_fall = None   # low before first rise is a boundary
    # Now clk[k] (if any) is a rising edge.
    while k < m:
        rise = clk[k]
        fall = clk[k + 1] if k + 1 < m else None
        # classify the low before this rise
        if prev_fall is None:
            gid = new_group()
            groups[gid]["bursts"].append([0, (samples[rise] >> 1) & 1, rise])
        else:
            low = rise - prev_fall
            if 40 <= low <= 60:
                groups[gid]["bursts"][-1][0] += 0  # same burst (count below)
            elif 160 <= low <= 240:
                groups[gid]["bursts"].append([0, (samples[rise] >> 1) & 1, rise])
            elif low >= 600:
                gid = new_group()
                groups[gid]["bursts"].append([0, (samples[rise] >> 1) & 1, rise])
            else:
                problems.append("error 2: CLK low of %d samples at %d (not 40..60, 160..240 or >=600)"
                                % (low, prev_fall))
                groups[gid]["bad"] = True
                # decision: treat as a burst boundary inside the same message
                groups[gid]["bursts"].append([0, (samples[rise] >> 1) & 1, rise])
        groups[gid]["bursts"][-1][0] += 1
        edge_group[k] = gid
        if fall is None:
            problems.append("error 2: CLK rises at %d and never falls (capture ends with CLK high)"
                            % rise)
            groups[gid]["bad"] = True
            groups[gid]["cut"] = True
            break
        edge_group[k + 1] = gid
        high = fall - rise
        if not 40 <= high <= 60:
            problems.append("error 2: CLK high of %d samples at %d (not 40..60)" % (high, rise))
            groups[gid]["bad"] = True
        prev_fall = fall
        k += 2

    # DAT edges
    for x in dat:
        if samples[x] & 1:
            problems.append("error 2: DAT edge at %d while CLK is 1" % x)
            if clk:
                j = bisect_right(clk, x) - 1
                if j >= 0:
                    groups[edge_group[j]]["bad"] = True
            continue
        j = bisect_right(clk, x) - 1           # clk[j] <= x
        a = clk[j] if j >= 0 else None
        b = clk[j + 1] if j + 1 < m else None
        bad = None
        if a is not None and b is not None and 40 <= b - a <= 60:
            bad = "inside a burst (CLK low %d)" % (b - a)
            g = edge_group[j]
        elif a is not None and x - a < 20:
            bad = "%d after a CLK edge" % (x - a)
            g = edge_group[j]
        elif b is not None and b - x < 20:
            bad = "%d before a CLK edge" % (b - x)
            g = edge_group[j + 1]
        if bad is not None:
            problems.append("error 2: DAT edge at %d %s" % (x, bad))
            groups[g]["bad"] = True

    # Framing
    for g in groups:
        bursts = g["bursts"]
        where = bursts[0][2] if bursts else -1
        err = False
        if not bursts:
            continue
        if not (bursts[0][0] == 5 and bursts[0][1] == 1):
            problems.append("error 3: message at %d does not start with marker (5,1), got (%d,%d)"
                            % (where, bursts[0][0], bursts[0][1]))
            err = True
        for bb in bursts[1:-1]:
            if bb[0] >= 5:
                problems.append("error 3: burst of %d pulses inside message at %d" % (bb[0], bb[2]))
                err = True
        if len(bursts) == 1:
            problems.append("error 4: message at %d has only one burst (cut off)" % where)
            err = True
        elif not (bursts[-1][0] == 5 and bursts[-1][1] == 0):
            problems.append("error 4: message at %d does not end with marker (5,0), got (%d,%d) (cut off)"
                            % (where, bursts[-1][0], bursts[-1][1]))
            err = True
        elif g.get("cut"):
            problems.append("error 4: message at %d cut off by end of capture" % where)
            err = True
        if err or g["bad"]:
            continue
        syms = []
        for bb in bursts[1:-1]:
            syms.append(2 * (bb[0] - 1) + bb[1])
        S = len(syms)
        K = (3 * S) // 8
        if not 2 <= K <= 16:
            problems.append("error 5: message at %d has %d symbols, K=%d bytes (need 2..16)"
                            % (where, S, K))
            continue
        if S != (8 * K + 2) // 3:
            problems.append("error 5: message at %d has %d symbols, expected %d for K=%d"
                            % (where, S, (8 * K + 2) // 3, K))
            continue
        val = 0
        for s in syms:
            val = (val << 3) | s
        pad = 3 * S - 8 * K
        if val & ((1 << pad) - 1):
            problems.append("error 5: message at %d has nonzero padding bits" % where)
            continue
        val >>= pad
        bs = [(val >> (8 * (K - 1 - i))) & 0xFF for i in range(K)]
        body, chk = bs[:-1], bs[-1]
        if _check(body) != chk:
            problems.append("error 5: message at %d check byte 0x%02X, expected 0x%02X"
                            % (where, chk, _check(body)))
            continue
        messages.append(body)
    return messages, problems


def decode(samples):
    """(messages, problems): the messages in their JSON form (SPEC.md,
    "Message"), in order; problems lists every error the spec names,
    empty only if the whole capture is valid. Must not raise on any input
    (an input it cannot make sense of is a problem)."""
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], ["decoder could not process capture: %r" % (e,)]
