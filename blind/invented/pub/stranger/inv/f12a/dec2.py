"""f12a (ABACUS): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is LINE (other bits
ignored). Stops at the first error (the spec allows it); messages are those
fully decoded before it.
"""
import re

WIRES = ["LINE"]

_RUN = re.compile(rb"\x00+|\x01+")
_T0 = bytes(i & 1 for i in range(256))


def _line_bytes(samples):
    try:
        return bytes(samples).translate(_T0)
    except Exception:  # values outside 0..255
        return bytes(int(v) & 1 for v in samples)


def _runs(samples):
    b = _line_bytes(samples)
    return [(b[m.start()], m.end() - m.start()) for m in _RUN.finditer(b)]


def _digit(n):
    if 38 <= n <= 62:
        return 0
    if 63 <= n <= 87:
        return 1
    if 88 <= n <= 112:
        return 2
    if 113 <= n <= 137:
        return 3
    return None


def _decode(samples):
    msgs, probs = [], []
    runs = _runs(samples)
    if not runs:
        return msgs, probs
    last = len(runs) - 1
    if runs[0][0] == 1:
        probs.append("first sample of the capture is 1")
        return msgs, probs
    if runs[last][0] == 1:
        probs.append("capture ends with LINE = 1")
    i = 1
    while i <= last:
        # SYNC (always a high run: runs alternate, run 0 and every GAP are low)
        n = runs[i][1]
        if i == last:
            probs.append(f"run {i}: frame cut off at SYNC")
            break
        if not 270 <= n <= 330:
            probs.append(f"run {i}: SYNC expected, high run of {n}")
            break
        i += 1
        digits = []
        t = None
        ok = True
        while t is None or len(digits) < t:
            if i == last:
                probs.append(f"run {i}: frame cut off in digit {len(digits)}")
                ok = False
                break
            d = _digit(runs[i][1])
            if d is None:
                probs.append(f"run {i}: digit {len(digits)} run of {runs[i][1]} outside windows")
                ok = False
                break
            digits.append(d)
            if t is None:
                t = 5 + 8 * (d + 1)
            i += 1
        if not ok:
            break
        # CLOSE
        if i == last:
            probs.append(f"run {i}: frame cut off at CLOSE")
            break
        if not 155 <= runs[i][1] <= 195:
            probs.append(f"run {i}: CLOSE expected, run of {runs[i][1]}")
            break
        i += 1
        # GAP (exists: CLOSE was not the last run)
        if runs[i][1] < 500:
            if i == last:
                probs.append(f"run {i}: last run used as GAP is {runs[i][1]} < 500")
            else:
                probs.append(f"run {i}: GAP of {runs[i][1]} < 500")
            break
        # check
        nch = digits[0] + 1
        s = 0
        for d in digits[:1 + 8 * nch]:
            s = (5 * s + d + 1) & 255
        c = 0
        for d in digits[1 + 8 * nch:]:
            c = (c << 2) | d
        if c != s:
            probs.append(f"run {i}: check value {c} received, {s} computed")
            break
        vals = []
        for ch in range(nch):
            v = 0
            for d in digits[1 + 8 * ch:9 + 8 * ch]:
                v = (v << 2) | d
            vals.append(v)
        msgs.append(vals)
        i += 1
    return msgs, probs


def decode(samples):
    """(messages, problems); never raises."""
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"cannot decode input: {e!r}"]
