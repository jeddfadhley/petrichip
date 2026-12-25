"""f16a (TESSERA-1): a strict decoder written from SPEC.md alone."""
import re

WIRES = ["LINE"]

_RUN = re.compile(rb"(.)\1*", re.S)
_CW = {(1, 1): "00", (1, 2): "01", (2, 1): "10", (2, 2): "110", (3, 1): "1110", (3, 2): "1111"}
_CODE = {v: k for k, v in _CW.items()}
_CLS = [0] * 269
for _k in range(1, 6):
    for _n in range(50 * _k - (8 + 2 * _k), 50 * _k + (8 + 2 * _k) + 1):
        _CLS[_n] = _k


def _cls(n):
    return _CLS[n] if n < 269 else 0


def crc12(bits):
    reg = 0x5A5
    for b in bits:
        f = (b == "1") ^ ((reg >> 11) & 1)
        reg = (reg << 1) & 0xFFF
        if f:
            reg ^= 0x9A7
    return reg


def encode_bits(bits):
    """Sender rule: cut bits into codewords, pad one 0 if needed -> [(H, G)]."""
    out, cur = [], ""
    for b in bits:
        cur += b
        if cur in _CODE:
            out.append(_CODE[cur])
            cur = ""
    if cur:
        cur += "0"
        out.append(_CODE[cur])
    return out


def _check_frame(syms):
    bits = "".join(_CW[s] for s in syms)
    if len(bits) < 8:
        return None, "fewer than 8 bits"
    c = int(bits[0:4], 2)
    L = int(bits[4:8], 2)
    if L > 14:
        return None, "L > 14"
    R = 20 + 8 * L
    if len(bits) < R:
        return None, "fewer than R bits"
    if encode_bits(bits[:R]) != syms:
        return None, "padding / symbols not as sender produces"
    if crc12(bits[:R - 12]) != int(bits[R - 12:R], 2):
        return None, "CRC-12 mismatch"
    data = [int(bits[8 + 8 * i:16 + 8 * i], 2) for i in range(L)]
    return {"chan": c, "data": data}, None


def _decode(samples):
    msgs, probs = [], []
    if len(samples) == 0:
        return msgs, ["empty capture (cut off)"]
    b = bytes(map((1).__and__, samples))
    if b[0] != 0:
        return msgs, ["first sample not low"]
    runs = [(m.end() - m.start()) for m in _RUN.finditer(b)]
    nr = len(runs)
    last = nr - 1
    # run i is low iff i is even
    if nr % 2 == 0 or runs[-1] < 1000:
        probs.append("last run not low or shorter than 1000 samples (capture cut off)")

    def skip(k):
        """Resynchronise: index of the next low run >= 1000 samples at index >= k."""
        if k % 2:
            k += 1
        while k < nr:
            if runs[k] >= 1000:
                return k
            k += 2
        return nr

    i = 0  # index of the low run we are waiting on
    while i < nr:
        h = i + 1
        if h > last:
            break
        if _cls(runs[h]) != 5:
            probs.append("run %d: high between frames is not SYNC (class 5)" % h)
            i = skip(h + 1)
            continue
        if h + 1 > last:
            probs.append("capture cut off inside frame")
            break
        if _cls(runs[h + 1]) != 1:
            if h + 1 == last:
                probs.append("capture cut off inside frame")
                break
            probs.append("run %d: low after SYNC not class 1" % (h + 1))
            i = skip(h + 1)
            continue
        D = runs[h] + runs[h + 1]
        units = 6
        syms = []
        j = h + 2
        err = None
        while True:
            if j > last:
                err = ("cut", j)
                break
            c = _cls(runs[j])
            if 1 <= c <= 3:
                if j + 1 > last:
                    err = ("cut", j + 1)
                    break
                g = _cls(runs[j + 1])
                if g not in (1, 2):
                    if j + 1 == last:
                        err = ("cut", j + 1)
                    else:
                        err = ("low run %d inside frame not class 1..2" % (j + 1), j + 1)
                    break
                syms.append((c, g))
                D += runs[j] + runs[j + 1]
                units += c + g
                j += 2
            elif c == 4:
                D += runs[j]
                units += 4
                break
            else:
                err = ("high run %d inside frame not class 1..4" % j, j)
                break
        if err is not None:
            if err[0] == "cut":
                probs.append("capture cut off inside frame")
                break
            probs.append(err[0])
            i = skip(err[1])
            continue
        # END is run j; the low after END is run j + 1
        if j + 1 > last:
            probs.append("capture cut off inside frame (ends on END high)")
            break
        N = 50 * units
        if 25 * abs(D - N) > N + 200:
            probs.append("frame at run %d: duration rule broken (D=%d N=%d)" % (h, D, N))
        else:
            msg, e = _check_frame(syms)
            if e:
                probs.append("frame at run %d: %s" % (h, e))
            else:
                msgs.append(msg)
        if j + 1 != last and runs[j + 1] < 1000:
            probs.append("run %d: low after END shorter than 1000 samples" % (j + 1))
        i = j + 1
    return msgs, probs


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], ["decoder could not make sense of input: %r" % (e,)]
