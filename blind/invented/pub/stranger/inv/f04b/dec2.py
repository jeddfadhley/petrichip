"""f04b (TURNSTILE): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is A, bit 1 is B.
Works on run lengths. Decisions on unclear points: see ../NOTES.md.
"""
import re

WIRES = ["A", "B"]

_MASK2 = bytes(i & 3 for i in range(256))
_RUN_RE = re.compile(rb"(.)\1*", re.S)
GAP = 500


def check(bs):
    c = 0
    for x in bs:
        c = ((c << 1) | (c >> 7)) & 0xFF
        c = (c + x) & 0xFF
    return c


def _to_bytes(samples):
    try:
        b = bytes(samples)
    except Exception:
        b = bytes((int(x) & 3) for x in samples)
    return b.translate(_MASK2)


def _st(s):
    return f"({s & 1},{(s >> 1) & 1})"


def _frame(fr):
    """fr: dict with the frame's edges (index, prev state, new state) and its
    first timing error. Returns (message, None) or (None, error)."""
    edges = fr["edges"]
    t0 = edges[0][0]
    if fr["bad"]:
        return None, fr["bad"]
    if edges[0][1] != 3:
        return None, f"frame at sample {t0} does not start at (1,1) but {_st(edges[0][1])}"
    steps = []
    for idx, p, q in edges:
        x = p ^ q
        if x == 1:          # A changed
            steps.append(1 if (p & 1) == ((p >> 1) & 1) else 0)
        elif x == 2:        # B changed
            steps.append(1 if (p & 1) != ((p >> 1) & 1) else 0)
        else:
            return None, f"both wires change at sample {idx}"
    n = len(steps)
    if n < 4 or steps[:4] != [1, 1, 1, 1]:
        return None, f"frame at sample {t0}: opening is not F F F F"
    # first run of >= 4 R in s5..sn
    k = 4
    run_end = None
    while k < n:
        if steps[k] == 0:
            e = k
            while e < n and steps[e] == 0:
                e += 1
            if e - k >= 4:
                run_end = e
                break
            k = e
        else:
            k += 1
    if run_end is None:
        return None, f"frame at sample {t0}: no closing turn"
    body = steps[4:run_end - 4]
    after = steps[run_end:]
    if len(after) > 3 or any(s != 1 for s in after):
        return None, (f"frame at sample {t0}: after the closing run only 0..3 F steps "
                      f"allowed, got {''.join('F' if s else 'R' for s in after)}")
    if edges[-1][2] != 3:
        return None, f"frame at sample {t0} ends at {_st(edges[-1][2])}, not (1,1)"
    bits = []
    zeros = 0
    expect_stuff = False
    for s in body:
        if expect_stuff:
            if s != 1:
                return None, f"frame at sample {t0}: stuffed F missing"
            expect_stuff = False
            zeros = 0
            continue
        bits.append(s)
        if s == 0:
            zeros += 1
            if zeros == 3:
                expect_stuff = True
        else:
            zeros = 0
    if expect_stuff:
        return None, f"frame at sample {t0}: stuffed F missing (body ends)"
    if len(bits) % 8 or len(bits) < 16:
        return None, f"frame at sample {t0}: bit count {len(bits)} not a multiple of 8 or < 16"
    by = []
    for i in range(0, len(bits), 8):
        v = 0
        for j in range(8):
            v |= bits[i + j] << j
        by.append(v)
    h = by[0]
    if (h & 15) != len(by) - 2:
        return None, f"frame at sample {t0}: length nibble {h & 15} wrong ({len(by)} bytes)"
    if check(by[:-1]) != by[-1]:
        return None, (f"frame at sample {t0}: check byte 0x{by[-1]:02X} wrong "
                      f"(expected 0x{check(by[:-1]):02X})")
    return {"addr": h >> 4, "data": by[1:-1]}, None


def _decode(samples):
    b = _to_bytes(samples)
    msgs, problems = [], []
    if not b:
        return msgs, problems
    if b[0] != 3:
        problems.append(f"capture does not start at (1,1) but {_st(b[0])}")
    frames = []
    cur = None
    prev_val = b[0]
    last = None
    first = True
    for m in _RUN_RE.finditer(b):
        idx = m.start()
        if first:
            first = False
            continue
        val = b[idx]
        if cur is None or idx - last >= GAP:
            cur = {"edges": [], "bad": None}
            frames.append(cur)
        else:
            d = idx - last
            if not 43 <= d <= 57 and cur["bad"] is None:
                cur["bad"] = f"timing: edge spacing {d} samples at sample {idx}"
        cur["edges"].append((idx, prev_val, val))
        prev_val = val
        last = idx
    for fr in frames:
        msg, err = _frame(fr)
        if err:
            problems.append(err)
        else:
            msgs.append(msg)
    if b[-1] != 3:
        problems.append(f"capture ends at {_st(b[-1])}, not (1,1) (message cut off)")
    return msgs, problems


def decode(samples):
    """(messages, problems); never raises."""
    try:
        return _decode(samples)
    except Exception as e:     # noqa: BLE001
        return [], [f"cannot decode input: {e!r}"]
