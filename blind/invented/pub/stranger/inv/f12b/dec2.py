"""f12b (PLAID): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 CLK, bit 1 DAT
(other bits ignored). All problems found are reported; messages are the
valid frames that start before the first problem.
"""
import bisect
import re

WIRES = ["CLK", "DAT"]

_RUN = re.compile(rb"\x00+|\x01+")
_TC = bytes(i & 1 for i in range(256))
_TD = bytes((i >> 1) & 1 for i in range(256))


def _wires(samples):
    try:
        b = bytes(samples)
        return b.translate(_TC), b.translate(_TD)
    except Exception:  # values outside 0..255
        return (bytes(int(v) & 1 for v in samples),
                bytes((int(v) >> 1) & 1 for v in samples))


def _decode(samples):
    msgs, probs = [], []   # probs: (sample index, text)
    n = len(samples)
    if n == 0:
        return [], []
    clk, dat = _wires(samples)
    if clk[0] or dat[0]:
        probs.append((0, "first sample is not idle"))
    if clk[n - 1] or dat[n - 1]:
        probs.append((n - 1, "cut off: last sample is not idle"))

    # CLK runs -> pulses
    falls = []
    pulses = []      # (start, fall, kind, value, first_of_burst)
    new_burst = True
    prev_pulse = False
    for m in _RUN.finditer(clk):
        a, e = m.start(), m.end()
        ln = e - a
        if clk[a] == 0:
            if not prev_pulse:
                continue          # the first CLK low run: any length
            if e == n:            # final low run after a pulse
                if ln < 500:
                    probs.append((a, f"cut off: final CLK low run of {ln} < 500"))
                new_burst = True
            elif 38 <= ln <= 62:
                new_burst = False
            elif ln >= 500:
                new_burst = True
            else:
                probs.append((a, f"CLK low run of {ln} between pulses"))
                new_burst = True
            continue
        prev_pulse = True
        if e == n:
            probs.append((a, "cut off: capture ends inside a CLK pulse"))
            break
        falls.append(e)
        if 38 <= ln <= 62:
            kind = "slot"
        elif 125 <= ln <= 175:
            kind = "sync"
        else:
            probs.append((a, f"CLK high run of {ln} outside both pulse windows"))
            kind = None
        pulses.append((a, e, kind, dat[e], new_burst))
        new_burst = False

    # hold rule: no DAT edge e with |e - f| <= 10 for any CLK fall f
    if falls:
        for m in _RUN.finditer(dat):
            ei = m.start()
            if ei == 0:
                continue
            j = bisect.bisect_left(falls, ei - 10)
            if j < len(falls) and falls[j] <= ei + 10:
                probs.append((ei, f"hold rule: DAT edge at {ei}, CLK fall at {falls[j]}"))

    # frames
    frames = []      # [start, [slot values]]
    cur = None
    for (a, f, kind, val, first) in pulses:
        if kind is None:
            cur = None            # already an error; frame is broken
            continue
        if first and kind != "sync":
            probs.append((a, "burst whose first pulse is not a SYNC"))
            cur = None
            continue
        if kind == "sync":
            if val != 1:
                probs.append((f, "SYNC with value 0"))
            cur = [a, []]
            frames.append(cur)
        elif cur is not None:
            cur[1].append(val)

    for (a, slots) in frames:
        k = len(slots)
        if k % 13 or not 2 <= k // 13 <= 9:
            probs.append((a, f"frame with K = {k} slots"))
            continue
        w = k // 13
        c = w - 1
        bad = False
        for r in range(13):
            if sum(slots[r * w:(r + 1) * w]) % 2 != 1:
                probs.append((a, f"row {r} parity even"))
                bad = True
        for j in range(c):
            if sum(slots[j::w]) % 2 != 0:
                probs.append((a, f"column {j} parity odd"))
                bad = True
        if bad:
            continue
        vals = []
        for j in range(c):
            v = 0
            for r in range(12):
                v = (v << 1) | slots[r * w + j]
            vals.append(v)
        msgs.append((a, vals))

    if probs:
        first = min(p[0] for p in probs)
        msgs = [m for m in msgs if m[0] < first]
    probs.sort(key=lambda p: p[0])
    return [m[1] for m in msgs], [f"@{i}: {t}" for i, t in probs]


def decode(samples):
    """(messages, problems); never raises."""
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"cannot decode input: {e!r}"]
