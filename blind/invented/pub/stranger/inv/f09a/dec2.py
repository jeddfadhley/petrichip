"""f09a (NINEPAIR): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is DATA.
"""
import re

WIRES = ["DATA"]

_TAB = bytes(i & 1 for i in range(256))
_RUN = re.compile(rb"\x00+|\x01+")


def _runs(samples):
    try:
        b = bytes(samples)
    except (ValueError, TypeError):
        b = bytes(int(x) & 1 for x in samples)
    b = b.translate(_TAB)
    return [(m.group()[0], m.end() - m.start()) for m in _RUN.finditer(b)]


def _cls(n):
    if 38 <= n <= 62:
        return 0
    if 63 <= n <= 87:
        return 1
    if 88 <= n <= 112:
        return 2
    return None


def _check(groups, p):
    a, b = 1, 0
    for v in list(groups) + [p]:
        a = (a + v) % 8
        b = (b + a) % 8
    return a, b


def _frame(runs, idx):
    """(message, None) or (None, problem)."""
    k = len(runs)
    cls = []
    for j, (lvl, n) in enumerate(runs):
        c = _cls(n)
        if c is None:
            return None, f"TIMING: frame {idx} run {j} (level {lvl}) is {n} samples"
        cls.append(c)
    if k % 2 == 0 or k < 9:
        return None, f"FRAMING: frame {idx} has {k} runs"
    m = (k - 1) // 2
    g = m - 3
    if g > 40:
        return None, f"FRAMING: frame {idx} has g={g} > 40"
    pairs = [3 * cls[2 * i] + cls[2 * i + 1] for i in range(m)]
    if pairs[0] != 8:
        return None, f"FRAMING: frame {idx} does not start with MARKER"
    if 8 in pairs[1:]:
        return None, f"FRAMING: frame {idx} has a MARKER after pair 0"
    p = cls[-1]
    groups = pairs[1:1 + g]
    if _check(groups, p) != (pairs[-2], pairs[-1]):
        return None, f"CHECK: frame {idx} check mismatch"
    bits = "".join(format(v, "03b") for v in groups)
    if p and "1" in bits[-p:]:
        return None, f"FRAMING: frame {idx} pad bit is 1"
    if p:
        bits = bits[:-p]
    return {"bits": bits}, None


def decode(samples):
    """(messages, problems); never raises."""
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"cannot decode: {e!r}"]


def _decode(samples):
    msgs, problems = [], []
    runs = _runs(samples)
    if not runs:
        return msgs, problems
    if runs[0][0] != 0:
        problems.append("capture does not start at level 0")
    i, nr, idx = 0, len(runs), 0
    while i < nr:
        if runs[i][0] == 0:
            i += 1
            continue
        start = j = i
        while j < nr:
            lvl, n = runs[j]
            if lvl == 0 and (n >= 500 or j == nr - 1):
                break
            j += 1
        if j >= nr:
            problems.append(f"CUT OFF: frame {idx} at end of capture")
            break
        msg, prob = _frame(runs[start:j], idx)
        if prob:
            problems.append(prob)
        else:
            msgs.append(msg)
        idx += 1
        i = j + 1
    return msgs, problems
