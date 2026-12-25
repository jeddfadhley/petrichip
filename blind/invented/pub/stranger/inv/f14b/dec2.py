"""f14b (SEESAW): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is A, bit 1 is B.
"""
from itertools import groupby

WIRES = ["A", "B"]

E_MIN = 1500
_SYMS = ((35, 85, 0), (110, 160, 1), (185, 235, 2), (260, 310, 3))


def _runs(samples):
    return [(v, sum(1 for _ in g)) for v, g in groupby(samples, key=lambda s: s & 3)]


def _sym(n):
    for lo, hi, s in _SYMS:
        if lo <= n <= hi:
            return s
    return None


def _check(data):
    c = len(data) & 255
    for b in data:
        c = (((c << 1) | (c >> 7)) & 255) ^ b
    return c


def _finish(syms, pos):
    where = f"message from run {pos}"
    if len(syms) % 4 or not 8 <= len(syms) <= 68:
        return None, f"{where}: {len(syms)} gap symbols (need a multiple of 4, 8-68)"
    bs = []
    for k in range(0, len(syms), 4):
        a, b, c, d = syms[k:k + 4]
        bs.append((a << 6) | (b << 4) | (c << 2) | d)
    data, chk = bs[:-1], bs[-1]
    want = _check(data)
    if chk != want:
        return None, f"{where}: check byte {chk}, computed {want}"
    return data, None


def _decode(samples):
    msgs, problems = [], []
    runs = _runs(samples)
    if not runs or (len(runs) == 1 and runs[0][0] == 0):
        return msgs, problems
    start = 1
    skipping = False
    if runs[0][0] != 0:
        problems.append(f"first run is v={runs[0][0]}, not idle (capture starts inside a message)")
        start = 0
        skipping = True         # resynchronise after the next E run
    last = len(runs) - 1
    lv, ln = runs[last]
    if lv != 0 or ln < E_MIN:
        problems.append(f"last run is v={lv} of {ln}: message cut off")
        end = last              # the last run is not part of any message
    else:
        end = last + 1
    syms = []
    npulse = 0
    prev_pulse = False
    bad = None
    mstart = start
    for i in range(start, end):
        v, n = runs[i]
        if skipping:
            if v == 0 and n >= E_MIN:
                skipping = False
                mstart = i + 1
            continue
        if v == 0:
            prev_pulse = False
            if n >= E_MIN:
                if bad is not None:
                    problems.append(bad)
                else:
                    m, err = _finish(syms, mstart)
                    if err:
                        problems.append(err)
                    else:
                        msgs.append(m)
                syms = []
                npulse = 0
                bad = None
                mstart = i + 1
                continue
            s = _sym(n)
            if s is None:
                if bad is None:
                    bad = f"run {i}: v=0 run of {n} fits no symbol window"
                s = 0
            syms.append(s)
            continue
        # v = 1, 2 or 3
        if bad is None:
            if v == 3:
                bad = f"run {i}: both wires high"
            elif not 25 <= n <= 55:
                bad = f"run {i}: pulse of {n} (need 25-55)"
            elif prev_pulse:
                bad = f"run {i}: pulse directly after a pulse"
            elif v != (1 if npulse % 2 == 0 else 2):
                bad = f"run {i}: pulse {npulse} on the wrong wire"
        npulse += 1
        prev_pulse = True
    if bad is not None:
        problems.append(bad)   # inside the cut-off message
    return msgs, problems


def decode(samples):
    """(messages, problems): the messages in their JSON form (SPEC.md,
    "Message"), in order; problems lists every error the spec names,
    empty only if the whole capture is valid. Must not raise on any input
    (an input it cannot make sense of is a problem)."""
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"cannot decode: {e!r}"]
