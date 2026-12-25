"""Strict PLAID decoder, written from TASK.md only. Usage:
    python3 decode.py TRACE.txt START_CLOCK [END_CLOCK]
TRACE lines: "<clock> <hex>" at each change (bit 0 CLK, bit 1 DAT).
Prints the decoded messages and any error. Also checks nominal timing (sender
rules) as warnings."""
import sys


def load(path, start, end):
    ch = []
    for line in open(path):
        n, v = line.split()
        ch.append((int(n), int(v, 16)))
    # sample array from start to end (exclusive)
    clk, dat = [], []
    i = 0
    cur = 0
    for k, (n, v) in enumerate(ch):
        if n <= start:
            cur = v
    idx = [n for n, _ in ch]
    vals = [v for _, v in ch]
    import bisect
    out_c = bytearray(end - start)
    out_d = bytearray(end - start)
    p = bisect.bisect_right(idx, start) - 1
    v = vals[p] if p >= 0 else 0
    for s in range(start, end):
        while p + 1 < len(idx) and idx[p + 1] <= s:
            p += 1
            v = vals[p]
        out_c[s - start] = v & 1
        out_d[s - start] = v >> 1 & 1
    return out_c, out_d


def runs(a):
    r = []
    s = 0
    for i in range(1, len(a) + 1):
        if i == len(a) or a[i] != a[s]:
            r.append((a[s], s, i - s))
            s = i
    return r


def decode(clk, dat):
    errs, warns, msgs = [], [], []
    n = len(clk)
    if clk[0] or dat[0]:
        errs.append("first sample not idle")
    if clk[-1] or dat[-1]:
        errs.append("last sample not idle")
    falls = [i for i in range(1, n) if clk[i - 1] == 1 and clk[i] == 0]
    dedges = [i for i in range(1, n) if dat[i] != dat[i - 1]]
    import bisect
    for e in dedges:
        k = bisect.bisect_left(falls, e - 10)
        if k < len(falls) and abs(falls[k] - e) <= 10:
            errs.append(f"hold rule: DAT edge {e} near fall {falls[k]}")
            break
    rr = runs(clk)
    # pulses
    pulses = []  # (kind, rise, fall, value)
    bursts = []
    cur = None
    for idx, (lv, s, L) in enumerate(rr):
        if lv == 1:
            if s + L >= n:
                errs.append("cut off high")
                break
            if 38 <= L <= 62:
                kind = "S"
            elif 125 <= L <= 175:
                kind = "Y"
            else:
                errs.append(f"bad high run {L} at {s}")
                kind = "?"
            f = s + L
            val = dat[f]
            if cur is None:
                cur = []
                bursts.append(cur)
            cur.append((kind, s, f, val))
        else:
            if idx == 0:
                continue
            if s + L >= n:   # final low run
                if L < 500:
                    errs.append("cut off: final low run < 500")
                cur = None
                continue
            if 38 <= L <= 62:
                pass
            elif L >= 500:
                cur = None
            else:
                errs.append(f"bad low run {L} at {s}")
    for b in bursts:
        if b[0][0] != "Y":
            errs.append(f"burst at {b[0][1]} does not start with SYNC")
            continue
        frames = []
        for kind, s, f, v in b:
            if kind == "Y":
                if v != 1:
                    errs.append(f"SYNC value 0 at {s}")
                frames.append([])
            else:
                frames[-1].append(v)
        for fr in frames:
            K = len(fr)
            if K % 13 or not (2 <= K // 13 <= 9):
                errs.append(f"bad K={K}")
                continue
            C = K // 13 - 1
            rows = [fr[r * (C + 1):(r + 1) * (C + 1)] for r in range(13)]
            for r, row in enumerate(rows):
                if sum(row) % 2 != 1:
                    errs.append(f"row parity even, row {r}")
            for j in range(C):
                if sum(rows[r][j] for r in range(13)) % 2:
                    errs.append(f"column parity odd, ch {j}")
            msgs.append([sum(rows[r][j] << (11 - r) for r in range(12)) for j in range(C)])
    # nominal sender timing warnings
    for b in bursts:
        for i, (kind, s, f, v) in enumerate(b):
            L = f - s
            if (kind == "S" and L != 50) or (kind == "Y" and L != 150):
                warns.append(f"non-nominal high {L} at {s}")
            if i + 1 < len(b) and b[i + 1][1] - f != 50:
                warns.append(f"non-nominal low {b[i+1][1]-f} at {f}")
    fset = set(falls)
    rises_first = set(b[0][1] for b in bursts)
    for e in dedges:
        ok = (e - 25) in fset or (e + 25) in rises_first
        if not ok:
            warns.append(f"DAT edge {e} not at fall+25 / first-SYNC-rise-25")
    return msgs, errs, warns


if __name__ == "__main__":
    path, start = sys.argv[1], int(sys.argv[2])
    end = int(sys.argv[3]) if len(sys.argv) > 3 else None
    if end is None:
        end = int(open(path).read().split()[-2]) + 100000
    c, d = load(path, start, end)
    msgs, errs, warns = decode(c, d)
    import json
    print(json.dumps(msgs))
    print("errors:", errs[:10])
    print("warnings:", len(warns), warns[:10])
