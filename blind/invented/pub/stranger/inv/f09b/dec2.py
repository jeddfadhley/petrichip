"""f09b (TRIWALK): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is LINE.
"""
import re

WIRES = ["LINE"]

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
    if 30 <= n <= 49:
        return 0
    if 50 <= n <= 69:
        return 1
    if 70 <= n <= 89:
        return 2
    return None


def crc(bits):
    reg = 0x5A
    for b in bits:
        t = (reg >> 7) ^ b
        reg = (reg << 1) & 0xFF
        if t:
            reg ^= 0x31
    return reg


def _num(bits):
    v = 0
    for b in bits:
        v = (v << 1) | b
    return v


def _frame(runs, idx):
    """(message, None) or (None, problem)."""
    if not 170 <= runs[0][1] <= 230:
        return None, f"TIMING: frame {idx} START is {runs[0][1]} samples"
    cls = [0]
    for j in range(1, len(runs)):
        lvl, n = runs[j]
        c = _cls(n)
        if c is None:
            return None, f"TIMING: frame {idx} run {j} (level {lvl}) is {n} samples"
        cls.append(c)
    last = len(cls) - 1
    end = None
    bits = []
    for j in range(1, len(cls)):
        s = (cls[j] - cls[j - 1]) % 3
        if s == 0:
            end = j
            break
        bits.append(s - 1)
    if end is None:
        return None, f"FRAMING: frame {idx} last run is not an END MARK"
    if end != last:
        return None, f"FRAMING: frame {idx} END MARK at run {end} is not last ({last})"
    n = len(bits)
    if n < 19 or (n - 19) % 8:
        return None, f"FRAMING: frame {idx} has {n} bits, not 19+8k"
    k = (n - 19) // 8
    count = _num(bits[7:11])
    if count != k:
        return None, f"FRAMING: frame {idx} count field {count} != {k}"
    if k > 14:
        return None, f"FRAMING: frame {idx} count {k} > 14"
    if crc(bits[:n - 8]) != _num(bits[n - 8:]):
        return None, f"CHECK: frame {idx} CRC mismatch"
    data = [_num(bits[11 + 8 * i:19 + 8 * i]) for i in range(k)]
    return {"node": _num(bits[:7]), "data": data}, None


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
    if runs[0][0] != 1:
        problems.append("capture does not start at level 1")
    i, nr, idx = 0, len(runs), 0
    while i < nr:
        if runs[i][0] == 1:
            i += 1
            continue
        start = j = i
        while j < nr:
            lvl, n = runs[j]
            if lvl == 1 and (n >= 500 or j == nr - 1):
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
