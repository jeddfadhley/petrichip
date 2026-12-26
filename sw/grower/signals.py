"""Reference senders: message bytes in, the wire out, one level per clock.

These are the truth the grown nets are scored against. This file does not use
the learner, and the learner does not use this file. A wire is a list of
[level, clocks] pieces between the first and the last change; `rest` is the
level before and after.
"""
import random


def line(bits=8, msb=False, stops=1, invert=False, gap=0, bit=16, parity=False):
    """A UART-like line, written out bit by bit."""
    hi = 0 if invert else 1

    def wire(msg):
        out = []
        for b in msg:
            out.append([1 - hi, bit])
            order = range(bits - 1, -1, -1) if msb else range(bits)
            for k in order:
                out.append([hi if b >> k & 1 else 1 - hi, bit])
            if parity:
                odd = bin(b & ((1 << bits) - 1)).count("1") & 1
                out.append([hi if odd else 1 - hi, bit])
            out.append([hi, stops * bit + gap])
        return out
    return hi, wire


def ember():
    """Invented. Rests low. Three uneven flares, then each byte high bit first.
    A bit is a high piece, 13 clocks for 1 and 31 for 0, then 18 low. A notch closes each
    byte (high 7, low 26) and a long flare closes the message."""
    def wire(msg):
        out = [[1, 41], [0, 11], [1, 6], [0, 23], [1, 17], [0, 9]]
        for b in msg:
            for i in range(8):
                out += [[1, 13 if (b << i) & 0x80 else 31], [0, 18]]
            out += [[1, 7], [0, 26]]
        return out + [[1, 73]]
    return 0, wire


def fern():
    """Invented. Rests high. An opening of low 29, high 8, low 5. Each byte low bit first: the line shows the
    opposite of the bit for 11 clocks, then goes high for 6. Low 21, high 14 parts the bytes."""
    def wire(msg):
        out = [[0, 29], [1, 8], [0, 5]]
        for j, b in enumerate(msg):
            if j:
                out += [[0, 21], [1, 14]]
            for i in range(8):
                out += [[0 if b >> i & 1 else 1, 11], [1, 6]]
        return out + [[0, 34]]
    return 1, wire


def moth():
    """Invented. Rests low. High 19, low 7, high 10 opens each byte, then low 12. A 1 is the shape
    high 9, low 4, high 6, low 8. A 0 is high 3, low 22. Six low bits only, lowest first. High 15, low 33 ends the byte."""
    def wire(msg):
        out = []
        for b in msg:
            out += [[1, 19], [0, 7], [1, 10], [0, 12]]
            for i in range(6):
                out += [[1, 9], [0, 4], [1, 6], [0, 8]] if b >> i & 1 else [[1, 3], [0, 22]]
            out += [[1, 15], [0, 33]]
        return out
    return 0, wire


SIGNALS = {
    "line-5": line(bit=5), "line-16": line(bit=16), "line-87": line(bit=87), "line-434": line(bit=434),
    "msb": line(msb=True, bit=20), "seven": line(bits=7, bit=20), "twostop": line(stops=2, bit=20),
    "inverted": line(invert=True, bit=20), "gap": line(gap=37, bit=20),
    "mixed": line(bits=7, msb=True, stops=2, invert=True, gap=9, bit=12),
    "ember": ember(), "fern": fern(), "moth": moth(),
}


def wren():
    """Invented, for the tests. Rests high. Low 50, high 21, then the bits, high bit first, with nothing between bytes.
    A 1 is low 9, high 27. A 0 is low 23, high 12. Low 44 ends the message."""
    def wire(msg):
        out = [[0, 50], [1, 21]]
        for b in msg:
            for i in range(8):
                out += [[0, 9], [1, 27]] if (b << i) & 0x80 else [[0, 23], [1, 12]]
        return out + [[0, 44]]
    return 1, wire


def held_out(seed):
    """A signal nobody has looked at: random opening, bit shapes, order, parting and closing."""
    r = random.Random(f"held-out {seed}")
    d = lambda a=3, b=60: r.randint(a, b)                          # noqa: E731
    rest = r.randint(0, 1)
    act = 1 - rest

    def alternating(first, n):
        return [[first if i % 2 == 0 else 1 - first, d()] for i in range(n)]
    opening = alternating(act, r.choice([1, 2, 3, 4, 5]))
    after = opening[-1][0]
    kind = r.choice(["level", "level-return", "width", "shapes"])
    nbits = r.choice([5, 6, 7, 8, 8, 8, 8])
    order = list(range(nbits)) if r.random() < 0.5 else list(range(7, 7 - nbits, -1))
    t, u, v, w = d(), d(), d(), d()
    while abs(u - v) < 2:
        v = d()
    flip = r.randint(0, 1)
    a = 1 - after                                                  # first level of a bit
    one, zero = {
        "level": ([[1 ^ flip, t]], [[flip, t]]),
        "level-return": ([[1 ^ flip, t], [after, w]], [[flip, t], [after, w]]),
        "width": ([[a, u], [after, w]], [[a, v], [after, w]]),
        "shapes": ([[a, u], [after, t], [a, d()], [after, w]], [[a, v], [after, d()]]),
    }[kind]
    # the parting ends at the level the bits expect
    parting = alternating(1 - after, 2) if r.random() < 0.6 else [[1 - after, d()], [after, d()]]
    per_byte = r.random() < 0.5                                    # opening for each byte, or once
    if kind != "level" and random.Random(f"no pause {seed}").random() < 0.5:
        parting = []                                               # bytes follow each other with nothing between
    closing = [[act, d()]] if r.random() < 0.5 else []

    def wire(msg):
        out = [] if per_byte else [list(x) for x in opening]
        for j, b in enumerate(msg):
            if per_byte:
                out += [list(x) for x in opening]
            elif j:
                out += [list(x) for x in parting]
            for k in order:
                out += [list(x) for x in (one if b >> k & 1 else zero)]
            if per_byte:
                out += [[rest, d_end]]
        if closing:
            out += [[rest, d_close]] + [list(x) for x in closing]
        return out
    d_end, d_close = d(), d()
    return (rest, wire), dict(kind=kind, bits=nbits, high_first=order[0] == 7, per_byte=per_byte, no_pause=not parting and not per_byte,
                              closing=bool(closing), opening=len(opening), rest=rest)


# ---- wires the grower cannot express: it must refuse these

def checksum(bit=16):
    rest, w = line(bit=bit)
    return rest, lambda msg: w(list(msg) + [sum(msg) & 0xFF])


def loose_pause(rng, bit=16):
    """The pause between two bytes changes every time."""
    rest, w = line(bit=bit)

    def wire(msg):
        out = []
        for b in msg:
            p = w([b])
            p[-1][1] += rng.randint(0, 40)
            out += p
        return out
    return rest, wire


def remember(bit=16):
    """Invented: the line changes level for a 1 and stays for a 0, so a level depends on the bits before."""
    def wire(msg):
        out, lv = [[0, bit], [1, bit]], 1
        for b in msg:
            for i in range(8):
                lv ^= b >> i & 1
                out.append([lv, bit])
        return out + [[1 - lv, 1], [0, bit]] if lv else out + [[0, bit]]
    return 1, wire


# ---- recordings

def levels(signal, msg, lead, tail):
    rest, wire = signal
    out = bytearray([rest]) * lead
    for lv, n in wire(msg):
        out += bytearray([lv]) * n
    return bytes(out + bytearray([rest]) * tail)


def message(rng, lo=1, hi=6):
    return [rng.randrange(256) for _ in range(rng.randint(lo, hi))]


def record(signal, rng, lo=1, hi=6):
    """(levels, bytes): what a grower is given."""
    msg = message(rng, lo, hi)
    return levels(signal, msg, rng.randint(5, 80), rng.randint(5, 80)), msg
