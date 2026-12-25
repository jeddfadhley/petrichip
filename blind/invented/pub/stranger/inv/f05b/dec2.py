"""f05b (RAILFLIP-T2): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is Z, bit 1 is O.
Other bits are ignored.
"""
import re

WIRES = ["Z", "O"]

_RUN = re.compile(rb"\x00+|\x01+|\x02+|\x03+")


def _crc(bits):
    r = 0xFF
    for j, b in enumerate(bits):
        p = 0x07 if j % 2 == 0 else 0x31
        f = ((r >> 7) & 1) ^ b
        r = (r << 1) & 0xFF
        if f:
            r ^= p
    return r


def _frame(bits, t0):
    """(message or None, problem or None)"""
    n = len(bits)
    if n < 6:
        return None, "frame at %d: only %d bits" % (t0, n)
    k = bits[3] << 2 | bits[4] << 1 | bits[5]
    if n != 16 * k + 16:
        return None, "frame at %d: %d bits, k=%d needs %d" % (t0, n, k, 16 * k + 16)
    body = bits[:6 + 16 * k]
    crc = 0
    for b in bits[6 + 16 * k:14 + 16 * k]:
        crc = crc << 1 | b
    want = _crc(body)
    if crc != want:
        return None, "frame at %d: CRC 0x%02X != computed 0x%02X" % (t0, crc, want)
    zeros = bits[:14 + 16 * k].count(0)
    close = [1, 1] if zeros % 2 == 0 else [0, 1]
    if bits[14 + 16 * k:] != close:
        return None, "frame at %d: closing %r, expected %r" % (t0, bits[-2:], close)
    ch = bits[0] << 2 | bits[1] << 1 | bits[2]
    words = []
    for w in range(k):
        v = 0
        for b in bits[6 + 16 * w:22 + 16 * w]:
            v = v << 1 | b
        words.append(v)
    return {"ch": ch, "words": words}, None


def _decode(samples):
    msgs, probs = [], []
    tend = len(samples)
    if tend == 0:
        return msgs, probs      # no samples, no edge: nothing to object to
    buf = bytes([x & 3 for x in samples])
    if buf[0] != 0:
        probs.append("sample 0 is not both-low (%d)" % buf[0])
        return msgs, probs
    # edges: (time, bit, both-wire level after the edge)
    edges = []
    prev = 0
    for m in _RUN.finditer(buf):
        s = m.start()
        v = buf[s]
        if s > 0:
            d = v ^ prev
            if d == 3:
                probs.append("both wires change at sample %d" % s)
                return msgs, probs
            edges.append((s, 1 if d == 2 else 0, v))
        prev = v
    if not edges:
        return msgs, probs
    if edges[0][0] < 500:
        probs.append("first edge at t=%d < 500" % edges[0][0])
        return msgs, probs
    frames = []
    cur = [edges[0]]
    for e in edges[1:]:
        dt = e[0] - cur[-1][0]
        if 40 <= dt <= 60:
            cur.append(e)
        elif dt >= 500:
            frames.append(cur)
            cur = [e]
        else:
            probs.append("edge interval %d at t=%d (not 40..60, not >= 500)" % (dt, e[0]))
            return msgs, probs
    frames.append(cur)
    for fr in frames:
        t0 = fr[0][0]
        # Before the first edge both wires are low: sample 0 is low and every
        # earlier frame is checked to end low, so only the end needs checking.
        if fr[-1][2] != 0:
            probs.append("frame at %d: wire high after its last edge (t=%d)"
                         % (t0, fr[-1][0]))
            return msgs, probs
        msg, p = _frame([e[1] for e in fr], t0)
        if p:
            probs.append(p)
            return msgs, probs
        msgs.append(msg)
    tl = frames[-1][-1][0]
    if tend - tl < 500:
        probs.append("capture cut off: %d samples after last edge" % (tend - tl))
    return msgs, probs


def decode(samples):
    """(messages, problems); never raises."""
    try:
        return _decode(samples)
    except Exception as e:     # noqa: BLE001
        return [], ["cannot decode input: %r" % (e,)]
