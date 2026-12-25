"""f13a (QUINTRUN): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is LINE.
"""
from itertools import groupby

WIRES = ["LINE"]

_INV = {1: 1, 2: 3, 3: 2, 4: 4}


def _sym(n):
    if 26 <= n <= 54:
        return 0
    if 56 <= n <= 84:
        return 1
    if 86 <= n <= 114:
        return 2
    if 116 <= n <= 144:
        return 3
    if 146 <= n <= 174:
        return 4
    return None


def _block(r):
    r = list(r)
    A = (r[0] + r[1] + r[2] + r[3] + r[4]) % 5
    B = (r[0] + 2 * r[1] + 3 * r[2] + 4 * r[3] + r[5]) % 5
    if A == 0:
        if B != 0:
            r[5] = (r[5] - B) % 5
    else:
        w = (B * _INV[A]) % 5
        if w == 0:
            r[4] = (r[4] - A) % 5
        else:
            r[w - 1] = (r[w - 1] - A) % 5
    return 125 * r[0] + 25 * r[1] + 5 * r[2] + r[3]


def _runs(samples):
    lv, ln = [], []
    for k, g in groupby(samples, key=lambda x: int(x) & 1):
        lv.append(k)
        ln.append(sum(1 for _ in g))
    return lv, ln


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"internal error: {e!r}"]


def _decode(samples):
    msgs, probs = [], []
    lv, ln = _runs(samples)
    M = len(lv)
    if M == 0:
        return [], ["empty capture: no R1 (not idle at start)"]
    if lv[0] != 1:
        probs.append("R1 low: not idle at start")
    if lv[-1] != 1:
        probs.append("RM low: line low at the end (cut off)")
    last = M - 1
    i = 1
    while i < M:
        if lv[i] == 1:
            # high run outside a frame: only reachable after an error (R1 low)
            i += 1
            continue
        if not (220 <= ln[i] <= 280):
            probs.append(f"run {i + 1}: low run of {ln[i]} outside a frame is not a START")
            i += 1
            continue
        start = i
        j = i + 1  # next symbol run
        n_blocks = None
        blocks = []
        fail = None  # None | "cut" | index of a non-symbol run
        values = []
        bad_value = False
        b = 0
        while True:
            need = 1 if n_blocks is None else n_blocks + 1
            if b >= need:
                break
            blk = []
            for _ in range(6):
                if j >= last:  # RM is never a symbol; past RM = cut off
                    fail = "cut"
                    break
                s = _sym(ln[j])
                if s is None:
                    fail = j
                    break
                blk.append(s)
                j += 1
            if fail is not None:
                break
            v = _block(blk)
            if n_blocks is None:
                if not 1 <= v <= 16:
                    probs.append(f"frame at run {start + 1}: header N={v} outside 1..16")
                    fail = "hdr"
                    break
                n_blocks = v
            else:
                if v > 255:
                    probs.append(f"frame at run {start + 1}: data block {b} value {v} > 255")
                    bad_value = True
                values.append(v)
            b += 1
        if fail == "cut":
            probs.append(f"frame at run {start + 1}: cut off (needs RM or runs past it)")
            break
        if fail == "hdr":
            i = j
            continue
        if fail is not None:
            probs.append(f"run {fail + 1}: length {ln[fail]} inside a frame is not a symbol")
            i = fail if lv[fail] == 0 else fail + 1
            continue
        # j: the (high) run after the last symbol; j <= last here
        if ln[j] < 300:
            probs.append(f"run {j + 1}: high run after frame is {ln[j]} < 300")
        if not bad_value:
            msgs.append(values)
        i = j + 1
    return msgs, probs
