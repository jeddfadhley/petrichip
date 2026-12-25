"""Strict HEXPAIR decoder written from TASK.md, for checking traces.

    python3 decode.py TRACE.txt START_CLOCK [END_CLOCK]

TRACE is run_handin.py's --trace output ("<clock> <hex>" per change). The
capture is LINE (bit 0) from START_CLOCK to END_CLOCK (default: last change
+ 1000). Prints the messages as JSON, or the first error.
"""
import json
import sys


def crc5(syms):
    c = 31
    for d in syms:
        for bit in range(4, -1, -1):
            f = ((c >> 4) ^ (d >> bit)) & 1
            c = (c << 1) & 31
            if f:
                c ^= 5
    return c


def edges(path, start, end):
    ch = []
    for ln in open(path):
        n, v = ln.split()
        ch.append((int(n), int(v, 16) & 1))
    level = 0
    for n, v in ch:
        if n <= start:
            level = v
    first = level
    out = []
    last = first
    for n, v in ch:
        if start < n < end and v != last:
            out.append((n - start, v))
            last = v
    return first, last, out


def decode(first, last, ev, stats=None):
    if first:
        raise ValueError("1: first sample high")
    if last:
        raise ValueError("2: last sample high")
    rises = []
    for i in range(0, len(ev), 2):
        (r, v1), (f, v2) = ev[i], ev[i + 1]
        assert v1 == 1 and v2 == 0
        w = f - r
        if not 33 <= w <= 47:
            raise ValueError(f"3: width {w} at {r}")
        rises.append(r)
    msgs = []
    open_ = False
    end_t = None
    for t in rises:
        if not open_:
            if end_t is not None and t - end_t < 3000:
                raise ValueError(f"8: gap {t - end_t} at {t}")
            if stats is not None and end_t is not None:
                stats.setdefault("gap", []).append(t - end_t)
            open_, prev_t, prev_pos, slots, syms = True, t, 0, [], []
            continue
        m = t - prev_t
        k = None
        for kk in range(1, 12):
            if abs(m - 100 * kk) <= 4 * kk + 6:
                k = kk
        if k is None:
            raise ValueError(f"4: interval {m} at {t}")
        if stats is not None:
            stats.setdefault("err", []).append(m - 100 * k)
        b = prev_pos + k - 6
        if not 0 <= b <= 5:
            raise ValueError(f"4: position {b} at {t}")
        slots.append(b)
        prev_t, prev_pos = t, b
        if len(slots) == 2:
            code = 6 * slots[0] + slots[1]
            slots = []
            if code in (32, 33, 34):
                raise ValueError(f"5: reserved {code}")
            if code == 35:
                if not 2 <= len(syms) <= 26:
                    raise ValueError(f"6: {len(syms)} symbols")
                if crc5(syms[:-1]) != syms[-1]:
                    raise ValueError(f"7: check {syms[-1]} != {crc5(syms[:-1])}")
                msgs.append(syms[:-1])
                open_ = False
                end_t = t
            else:
                syms.append(code)
    if open_:
        raise ValueError("9: capture ends inside a message")
    return msgs


if __name__ == "__main__":
    path, start = sys.argv[1], int(sys.argv[2])
    end = int(sys.argv[3]) if len(sys.argv) > 3 else None
    if end is None:
        end = max(int(l.split()[0]) for l in open(path)) + 1000
    first, last, ev = edges(path, start, end)
    st = {}
    print(json.dumps(decode(first, last, ev, st)))
    if st.get("err"):
        print("interval error range", min(st["err"]), max(st["err"]))
    if st.get("gap"):
        print("gaps", min(st["gap"]), max(st["gap"]))
