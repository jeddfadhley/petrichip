"""f01b (TWO-OF-FOUR): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is LINE.
"""
from itertools import groupby

WIRES = ["LINE"]

_PAT = {"LSSL": 0, "LSLS": 1, "SLSL": 2, "SLLS": 3}


def _crc16(data):
    c = 0xFFFF
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def _runs(samples):
    return [(k, sum(1 for _ in g)) for k, g in groupby(int(s) & 1 for s in samples)]


def _cls(n):
    if 33 <= n <= 47:
        return "S"
    if 53 <= n <= 67:
        return "L"
    return None


def decode(samples):
    """(messages, problems); problems is empty only for a valid capture.
    Decoding stops at the first error; messages holds the frames decoded
    before it."""
    messages, problems = [], []
    try:
        runs = _runs(samples)
    except Exception as e:  # noqa: BLE001
        return [], ["cannot read samples: %r" % (e,)]
    if not runs:
        return messages, problems
    if runs[0][0] == 0:
        return messages, ["run 0 is low (not idle)"]
    last_low = runs[-1][0] == 0
    nr = len(runs)
    i = 1
    stop = False
    while i < nr and not stop:
        # idle: a frame begins at run i
        first = True
        syms = []
        while True:
            if nr - i < 4:
                problems.append("run %d: message cut off (%d runs left)" % (i, nr - i))
                stop = True
                break
            ns = [runs[i + k][1] for k in range(4)]
            c = [_cls(x) for x in ns[:3]]
            if None in c:
                problems.append("run %d: group run without class %r" % (i, ns))
                stop = True
                break
            p3 = "".join(c)
            if p3 == "SSL" and not first:
                if ns[3] < 160:
                    problems.append("run %d: END group without gap (%d samples)" % (i + 3, ns[3]))
                    stop = True
                    break
                i += 4
                break  # frame ended; the gap is idle
            c4 = _cls(ns[3])
            if c4 is None:
                problems.append("run %d: group run 4 without class (%d samples)" % (i + 3, ns[3]))
                stop = True
                break
            pat = p3 + c4
            if first:
                if pat != "LLSS":
                    problems.append("run %d: first group %s is not START" % (i, pat))
                    stop = True
                    break
                first = False
            else:
                s = _PAT.get(pat)
                if s is None:
                    problems.append("run %d: illegal group %s" % (i, pat))
                    stop = True
                    break
                syms.append(s)
            i += 4
        if stop:
            break
        ng = len(syms)
        if ng % 8 != 0 or not 16 <= ng <= 72:
            problems.append("run %d: bad symbol count %d" % (i - 1, ng))
            break
        words = []
        for k in range(0, ng, 8):
            v = 0
            for s in syms[k:k + 8]:
                v = (v << 2) | s
            words.append(v)
        data = []
        for w in words[:-1]:
            data += [w >> 8, w & 0xFF]
        if _crc16(data) != words[-1]:
            problems.append("run %d: CRC-16 mismatch" % (i - 1))
            break
        messages.append(words[:-1])
    if last_low:
        problems.append("last run is low (cut off)")
    return messages, problems
