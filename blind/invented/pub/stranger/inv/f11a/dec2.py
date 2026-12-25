"""f11a (STAIRCASE-RUNS): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is LINE.
Decoding stops at the first error (the spec: "messages decoded before it
may be returned"); exactly one problem is then reported.
"""

WIRES = ["LINE"]

MIN_GAP = 1000
S_MIN, S_MAX = 600, 2700


def _crc8(data):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def _units(n, S):
    """k such that a run of n samples 'is k units', or None."""
    k0 = (16 * n) // S
    for k in (k0 - 1, k0, k0 + 1, k0 + 2):
        if k >= 0 and abs(64 * n - 4 * k * S) <= S:
            return k
    return None


def _edges(samples):
    """Level of sample 0 and the times of all edges of bit 0."""
    edges = []
    prev = samples[0] & 1
    first = prev
    app = edges.append
    i = 0
    for v in samples:
        b = v & 1
        if b != prev:
            app(i)
            prev = b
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
    if first != 0:
        problems.append("sample 0 is not low")
        return msgs, problems
    n_e = len(E)
    i = 0
    last_end = None
    while i < n_e:
        t0 = E[i]
        if last_end is not None and t0 - last_end < MIN_GAP:
            problems.append("edge at %d only %d samples after previous message ended at %d (< %d)"
                            % (t0, t0 - last_end, last_end, MIN_GAP))
            return msgs, problems
        # staircase: edges i .. i+4
        if i + 4 >= n_e:
            problems.append("message at %d cut off in staircase" % t0)
            return msgs, problems
        S = E[i + 4] - t0
        if not (S_MIN <= S <= S_MAX):
            problems.append("message at %d: S=%d outside %d..%d" % (t0, S, S_MIN, S_MAX))
            return msgs, problems
        for j, want in enumerate((8, 4, 2, 2)):
            run = E[i + j + 1] - E[i + j]
            if abs(64 * run - 4 * want * S) > S:
                problems.append("message at %d: staircase run %d (%d samples) is not %d units (S=%d)"
                                % (t0, j, run, want, S))
                return msgs, problems
        i += 4  # edge starting the first digit run

        digits = []
        need = None
        N = 0
        while need is None or len(digits) < need:
            if i + 1 >= n_e:
                problems.append("message at %d cut off after %d digits" % (t0, len(digits)))
                return msgs, problems
            run = E[i + 1] - E[i]
            k = _units(run, S)
            if k is None or not 2 <= k <= 5:
                problems.append("message at %d: digit %d run at %d (%d samples) is not 2..5 units (S=%d)"
                                % (t0, len(digits), E[i], run, S))
                return msgs, problems
            digits.append(k - 2)
            i += 1
            if len(digits) == 2:
                N = digits[0] * 4 + digits[1] + 1
                need = 4 * N + 6
        # end pulse: rising edge E[i], falling E[i+1]
        if i + 1 >= n_e:
            problems.append("message at %d cut off before end pulse fell" % t0)
            return msgs, problems
        run = E[i + 1] - E[i]
        if abs(64 * run - 4 * 6 * S) > S:
            problems.append("message at %d: end pulse at %d (%d samples) is not 6 units (S=%d)"
                            % (t0, E[i], run, S))
            return msgs, problems
        last_end = E[i + 1]
        i += 2
        byts = []
        for b in range(N + 1):
            d = digits[2 + 4 * b: 6 + 4 * b]
            byts.append((d[0] << 6) | (d[1] << 4) | (d[2] << 2) | d[3])
        data, C = byts[:N], byts[N]
        want = _crc8([N - 1] + data)
        if C != want:
            problems.append("message at %d: check 0x%02X differs from CRC 0x%02X" % (t0, C, want))
            return msgs, problems
        msgs.append(data)
    return msgs, problems
