"""f03a (RUNTRIT): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is wire DATA.
"""
from itertools import groupby

WIRES = ["DATA"]


def _crc8(data):
    c = 0
    for d in data:
        c ^= d
        for _ in range(8):
            if c & 0x80:
                c = ((c << 1) ^ 0x07) & 0xFF
            else:
                c = (c << 1) & 0xFF
    return c


def _runs(samples):
    return [(lvl, sum(1 for _ in g)) for lvl, g in groupby(int(s) & 1 for s in samples)]


def _trit(n):
    if 42 <= n <= 58:
        return 0
    if 70 <= n <= 90:
        return 1
    if 98 <= n <= 122:
        return 2
    return None


def _frame(trits):
    """Return (message, None) or (None, error string)."""
    if len(trits) % 2:
        return None, "odd trit count"
    g = len(trits) // 2
    bits = []
    for k in range(g):
        a, b = trits[2 * k], trits[2 * k + 1]
        if a == 2 and b == 2:
            return None, f"trit pair (2,2) at pair {k}"
        v = 3 * a + b
        bits += [(v >> 2) & 1, (v >> 1) & 1, v & 1]
    nbits = 3 * g
    nbytes = nbits // 8
    pad = nbits - 8 * nbytes
    if not 2 <= nbytes <= 16:
        return None, f"bad length: {nbits} bits ({nbytes} bytes)"
    if pad > 2:
        return None, f"bad padding: {pad} pad bits"
    if any(bits[8 * nbytes:]):
        return None, "non-zero pad bits"
    data = []
    for i in range(nbytes):
        v = 0
        for b in bits[8 * i:8 * i + 8]:
            v = (v << 1) | b
        data.append(v)
    if _crc8(data[:-1]) != data[-1]:
        return None, "CRC mismatch"
    return data[:-1], None


def decode(samples):
    """(messages, problems). Stops at the first error (allowed by SPEC)."""
    messages = []
    try:
        runs = _runs(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"unreadable capture: {e!r}"]
    try:
        nr = len(runs)
        if nr == 0:
            return messages, []
        if runs[0][0] == 1:
            return messages, ["first run is high (line not idle low)"]
        i = 1
        while True:
            # state IDLE; runs[i] (if any) is high
            if i >= nr:
                return messages, []
            n = runs[i][1]
            if i == nr - 1:
                return messages, [f"cut off: capture ends in high run (run {i})"]
            if not 180 <= n <= 220:
                return messages, [f"bad START: high run of {n} (run {i})"]
            i += 1
            trits = []
            while True:
                # state FRAME
                if i >= nr:
                    return messages, ["cut off: capture ends inside a frame"]
                lvl, n = runs[i]
                if lvl == 0 and n >= 400:
                    break
                if lvl == 1 and i == nr - 1:
                    return messages, [f"cut off: capture ends in high run (run {i})"]
                t = _trit(n)
                if t is None:
                    return messages, [f"timing out of tolerance: {'high' if lvl else 'low'} "
                                      f"run of {n} in frame (run {i})"]
                trits.append(t)
                i += 1
            msg, err = _frame(trits)
            if err:
                return messages, [f"bad frame ending at run {i}: {err}"]
            messages.append(msg)
            i += 1
    except Exception as e:  # noqa: BLE001
        return messages, [f"decoder could not make sense of input: {e!r}"]
