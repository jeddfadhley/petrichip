"""f03b (TESSERA): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is wire LINE.
"""
from itertools import groupby

WIRES = ["LINE"]


def _runs(samples):
    return [(lvl, sum(1 for _ in g)) for lvl, g in groupby(int(s) & 1 for s in samples)]


def _sym(n):
    if 33 <= n <= 47:
        return 0
    if 72 <= n <= 88:
        return 1
    if 111 <= n <= 129:
        return 2
    if 150 <= n <= 170:
        return 3
    return None


def _check(digits):
    k = sum((2 * i + 1) * s for i, s in enumerate(digits)) % 16
    return [k // 4, k % 4]


def _frame(syms):
    n = len(syms)
    if n < 10 or n > 58 or (n - 4) % 6:
        return None, f"bad symbol count {n}"
    if syms[-2:] != _check(syms[:-2]):
        return None, "check digits mismatch"
    ch = syms[0] * 4 + syms[1]
    vals = []
    for j in range((n - 4) // 6):
        v = 0
        for d in syms[2 + 6 * j:8 + 6 * j]:
            v = v * 4 + d
        vals.append(v)
    return {"ch": ch, "vals": vals}, None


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
        if runs[0][0] == 0:
            return messages, ["first run is low (line not idle high)"]
        i = 1
        while True:
            # state IDLE; runs[i] (if any) is low
            if i >= nr:
                return messages, []
            n = runs[i][1]
            if i == nr - 1:
                return messages, [f"cut off: capture ends in START low (run {i})"]
            if not 372 <= n <= 428:
                return messages, [f"bad START low: {n} (run {i})"]
            i += 1
            n = runs[i][1]
            if i == nr - 1:
                return messages, [f"cut off: capture ends in START high (run {i})"]
            if not 88 <= n <= 112:
                return messages, [f"bad START high: {n} (run {i})"]
            i += 1
            syms = []
            while True:
                # state FRAME; runs[i] is low
                if i >= nr:
                    return messages, ["cut off: capture ends inside a frame"]
                L = runs[i][1]
                if i == nr - 1:
                    return messages, [f"cut off: capture ends in symbol low run (run {i})"]
                s = _sym(L)
                if s is None:
                    return messages, [f"timing out of tolerance: symbol low run of {L} (run {i})"]
                syms.append(s)
                H = runs[i + 1][1]
                i += 2
                if H >= 600:
                    break
                if not 186 <= L + H <= 214:
                    return messages, [f"timing out of tolerance: symbol period "
                                      f"{L}+{H}={L + H} (run {i - 2})"]
                if i >= nr:
                    return messages, ["cut off: capture ends inside a frame (short high)"]
            msg, err = _frame(syms)
            if err:
                return messages, [f"bad frame ending at run {i - 1}: {err}"]
            messages.append(msg)
    except Exception as e:  # noqa: BLE001
        return messages, [f"decoder could not make sense of input: {e!r}"]
