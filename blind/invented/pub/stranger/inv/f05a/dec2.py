"""f05a (GAPQUAD-251): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is DATA (idle high).
Other bits are ignored.
"""
import re

WIRES = ["DATA"]

_RUN = re.compile(rb"\x00+|\x01+")


def _cls(L):
    """symbol class 1..4 for 1T..4T, or 0 if unclassified."""
    if 30 <= L <= 50:
        return 1
    if 68 <= L <= 92:
        return 2
    if 106 <= L <= 134:
        return 3
    if 144 <= L <= 176:
        return 4
    return 0


def _check(dibits):
    s = 0
    for k, d in enumerate(dibits):
        s += (k + 1) * (d + 1)
    return s % 251


def _decode(samples):
    msgs, probs = [], []
    b = bytes([x & 1 for x in samples])
    if b"\x00" not in b:
        # rule 5: no low run at all -> valid, no messages (also empty)
        return msgs, probs
    runs = [(m.end() - m.start(), b[m.start()]) for m in _RUN.finditer(b)]
    n = len(runs)
    L, lv = runs[0]
    if lv == 0:
        probs.append("first run is low (L=%d)" % L)
        return msgs, probs
    if L < 400:
        probs.append("first run high with L=%d < 400" % L)
        return msgs, probs
    pos = L          # sample index of the start of the next run
    i = 1
    while i < n:
        # between frames: a low run, must be a 4T start pulse
        L, lv = runs[i]
        if i == n - 1:
            probs.append("capture cut off: ends low at sample %d" % pos)
            return msgs, probs
        if not 144 <= L <= 176:
            probs.append("start pulse at sample %d has L=%d, not 4T" % (pos, L))
            return msgs, probs
        fstart = pos
        pos += L
        i += 1
        dib = []
        while True:
            L, lv = runs[i]          # high run
            if L >= 400:             # idle gap: frame ends
                pos += L
                i += 1
                break
            if i == n - 1:
                probs.append("capture cut off: frame at %d ends in high run L=%d < 400"
                             % (fstart, L))
                return msgs, probs
            c = _cls(L)
            if not c:
                probs.append("unclassified high run L=%d at sample %d in frame" % (L, pos))
                return msgs, probs
            dib.append(c - 1)
            pos += L
            i += 1
            L, lv = runs[i]          # closing low pulse
            if i == n - 1:
                probs.append("capture cut off: ends low at sample %d" % pos)
                return msgs, probs
            if not 30 <= L <= 50:
                probs.append("closing pulse L=%d at sample %d not 1T" % (L, pos))
                return msgs, probs
            pos += L
            i += 1
        m = len(dib)
        if m % 4 or m < 8 or m > 68:
            probs.append("frame at %d: bad symbol count m=%d" % (fstart, m))
            return msgs, probs
        data = dib[:-4]
        c = 0
        for d in dib[-4:]:
            c = c * 4 + d
        want = _check(data)
        if c != want:
            probs.append("frame at %d: check %d != computed %d" % (fstart, c, want))
            return msgs, probs
        msg = []
        for j in range(0, len(data), 4):
            msg.append(data[j] << 6 | data[j + 1] << 4 | data[j + 2] << 2 | data[j + 3])
        msgs.append(msg)
    return msgs, probs


def decode(samples):
    """(messages, problems); never raises."""
    try:
        return _decode(samples)
    except Exception as e:     # noqa: BLE001
        return [], ["cannot decode input: %r" % (e,)]
