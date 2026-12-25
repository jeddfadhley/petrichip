"""Strict GAPQUAD-251 decoder written from TASK.md, for self-checking.

    python3 handin/f05a/decode.py TRACE.txt START_CLOCK [END_CLOCK] [MSGS.json]
"""
import json
import sys


def runs(trace, start, end, wire=0):
    ch = []
    for line in open(trace):
        c, v = line.split()
        ch.append((int(c), int(v, 16) >> wire & 1))
    lvl, t = None, start
    for c, v in ch:
        if c <= start:
            lvl = v
    out = []
    for c, v in ch:
        if c <= start or c >= end:
            continue
        if v != lvl:
            out.append((lvl, c - t))
            lvl, t = v, c
    out.append((lvl, end - t))
    return out


def cls(L):
    for k, (a, b) in enumerate([(30, 50), (68, 92), (106, 134), (144, 176)]):
        if a <= L <= b:
            return k + 1
    return None


def check(dibits):
    return sum((k + 1) * (d + 1) for k, d in enumerate(dibits)) % 251


def decode(rs):
    if not rs or rs[0][0] != 1 or rs[0][1] < 400:
        raise ValueError("bad first run %r" % (rs[:1],))
    msgs, i = [], 1
    lens = []
    while i < len(rs):
        lv, L = rs[i]
        assert lv == 0
        if cls(L) != 4:
            raise ValueError("bad start pulse L=%d at run %d" % (L, i))
        i += 1
        m = []
        while True:
            if i >= len(rs):
                raise ValueError("cut off")
            lv, L = rs[i]
            if L >= 400:
                i += 1
                break
            c = cls(L)
            if c is None:
                raise ValueError("bad high run L=%d" % L)
            m.append(c - 1)
            lens.append(L)
            i += 1
            if i >= len(rs):
                raise ValueError("cut off low")
            if cls(rs[i][1]) != 1:
                raise ValueError("bad closing pulse L=%d" % rs[i][1])
            lens.append(rs[i][1])
            i += 1
        if len(m) % 4 or not 8 <= len(m) <= 68:
            raise ValueError("bad m=%d" % len(m))
        data, ck = m[:-4], m[-4:]
        C = ck[0] << 6 | ck[1] << 4 | ck[2] << 2 | ck[3]
        if C != check(data):
            raise ValueError("check mismatch")
        msgs.append([data[j] << 6 | data[j + 1] << 4 | data[j + 2] << 2 | data[j + 3]
                     for j in range(0, len(data), 4)])
    return msgs, sorted(set(lens))


if __name__ == "__main__":
    tr, st = sys.argv[1], int(sys.argv[2])
    last = int(open(tr).read().split()[-2])
    end = int(sys.argv[3]) if len(sys.argv) > 3 else last + 100000
    msgs, lens = decode(runs(tr, st, end))
    print("decoded", msgs)
    print("run lengths seen", lens)
    if len(sys.argv) > 4:
        want = [it["msg"] for it in json.load(open(sys.argv[4]))]
        print("MATCH" if want == msgs else "MISMATCH")
