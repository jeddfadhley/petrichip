"""f17b (NOTCH): a strict decoder written from SPEC.md alone."""
import re

WIRES = ["FRAME", "MARK"]

_RUN = re.compile(b"\x00+|\x01+")


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], ["undecodable input: %r" % (e,)]


def _decode(samples):
    n = len(samples)
    if n == 0:
        return [], []
    fb = bytes([x & 1 for x in samples])
    mb = bytes([(x >> 1) & 1 for x in samples])
    if fb[0] or mb[0]:
        return [], ["wire high at sample 0"]
    runs = [(m.start(), m.end()) for m in _RUN.finditer(fb)]
    marks = [m.start() for m in _RUN.finditer(mb)][1:]   # MARK edge positions
    nm = len(marks)
    mp = 0
    msgs, probs = [], []

    def outside(limit):
        nonlocal mp
        while mp < nm and marks[mp] < limit:
            probs.append("MARK edge at %d outside every message" % marks[mp])
            mp += 1

    nr = len(runs)
    i = 1
    while i < nr:
        s0 = runs[i][0]
        outside(s0)
        bad = False
        slots = []                          # (s, e) of every slot, HEADER first
        high = True
        while True:
            s, e = runs[i]
            ln = e - s
            if high:
                if e == n:
                    probs.append("cut off: FRAME HIGH run at %d reaches end of capture" % s)
                    return msgs, probs
                if not 240 <= ln <= 1040:
                    probs.append("slot at %d: length %d outside 240..1040" % (s, ln))
                    bad = True
            else:
                if ln > 1040:
                    i += 1
                    break                   # GAP (may reach end of capture)
                if e == n:
                    probs.append("cut off: FRAME LOW run at %d reaches end of capture" % s)
                    return msgs, probs
                if ln < 240:
                    probs.append("slot at %d: length %d under 240" % (s, ln))
                    bad = True
            slots.append((s, e))
            high = not high
            i += 1
        syms = []
        for k, (s, e) in enumerate(slots):
            own = []
            while mp < nm and marks[mp] < e:
                own.append(marks[mp])       # all >= s: earlier ones already consumed
                mp += 1
            if k == 0:
                if own:
                    probs.append("HEADER slot at %d owns %d MARK edge(s)" % (s, len(own)))
                    bad = True
                continue
            if len(own) != 1:
                probs.append("data slot at %d owns %d MARK edges" % (s, len(own)))
                bad = True
                syms.append(0)
                continue
            d, T = own[0] - s, e - s
            for v in range(4):
                if 10 * abs(5 * d - (v + 1) * T) <= 3 * T:
                    syms.append(v)
                    break
            else:
                probs.append("data slot at %d: MARK edge at %d in no window" % (s, own[0]))
                bad = True
                syms.append(0)
        nd = len(syms)
        if nd < 8:
            probs.append("message at %d: %d data slots, fewer than 8" % (s0, nd))
            continue
        addr = (syms[0] << 2) | syms[1]
        N = (syms[2] << 2) | syms[3]
        if nd != 4 * N + 8:
            probs.append("message at %d: %d data slots, N=%d needs %d" % (s0, nd, N, 4 * N + 8))
            continue
        if bad:
            continue
        x = 0
        for v in syms[:-4]:
            x = (7 * x + v + 1) & 0xFF
        c = syms[-4:]
        chk = (c[0] << 6) | (c[1] << 4) | (c[2] << 2) | c[3]
        if chk != x:
            probs.append("message at %d: CHECK mismatch (got %d, want %d)" % (s0, chk, x))
            continue
        data = []
        for k in range(4, nd - 4, 4):
            data.append((syms[k] << 6) | (syms[k + 1] << 4) | (syms[k + 2] << 2) | syms[k + 3])
        msgs.append({"addr": addr, "data": data})
    outside(n + 1)
    return msgs, probs
