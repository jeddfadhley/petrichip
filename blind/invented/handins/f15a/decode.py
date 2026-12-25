"""Strict TURNSTILE decoder written from TASK.md, for checking traces.

    python3 decode.py TRACE.txt START_CLOCK [END_CLOCK] [--expect MSGS.json]

TRACE is kit/run_handin.py's --trace output. The capture is clocks
START..END-1 (END defaults to the last change + 100000)."""
import json
import sys


def check(msg):
    c = 0x5A
    for b in msg:
        c = ((c << 1) | (c >> 7)) & 0xFF
        c ^= b
    return c


def decode(levels_edges, first_level, length, nominal_check=True):
    """levels_edges: list of (time, new level) relative to capture start."""
    errs, msgs, stats = [], [], {"T": [], "A": [], "B": []}
    if first_level:
        errs.append("first sample high")
    edges = levels_edges
    if edges and length - edges[-1][0] < 400:
        errs.append("message cut off")
    groups, cur = [], []
    for e in edges:
        if cur and e[0] - cur[-1][0] >= 400:
            groups.append(cur)
            cur = []
        cur.append(e)
    if cur:
        groups.append(cur)
    for gi, g in enumerate(groups):
        if len(g) % 2:
            errs.append(f"msg {gi}: odd edge count")
            continue
        if g[0][1] != 1:
            errs.append(f"msg {gi}: first edge not a rise")
        syms, prev_t, ok = [], None, True
        for k in range(1, len(g)):
            iv = g[k][0] - g[k - 1][0]
            if 42 <= iv <= 58:
                kind = "T"
            elif 90 <= iv <= 110:
                kind = "A"
            elif 138 <= iv <= 162:
                kind = "B"
            else:
                errs.append(f"msg {gi}: bad interval {iv} at edge {k}")
                ok = False
                break
            stats[kind].append(iv)
            if kind == "T":
                if prev_t:
                    errs.append(f"msg {gi}: two T in a row")
                    ok = False
                prev_t = True
                continue
            prev_t = False
            syms.append(g[k][1] << 1 | (kind == "B"))
        if not ok:
            continue
        if len(syms) % 4 or not 8 <= len(syms) <= 64:
            errs.append(f"msg {gi}: {len(syms)} data edges")
            continue
        by = [syms[i] << 6 | syms[i + 1] << 4 | syms[i + 2] << 2 | syms[i + 3]
              for i in range(0, len(syms), 4)]
        data, k = by[:-1], by[-1]
        if check(data) != k:
            errs.append(f"msg {gi}: check {k:02x} != {check(data):02x}")
            continue
        msgs.append(data)
    # gaps between messages
    for a, b in zip(groups, groups[1:]):
        if b[0][0] - a[-1][0] < 776:
            errs.append(f"gap {b[0][0] - a[-1][0]} < 776")
    return msgs, errs, stats


def load_trace(path, start, end):
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split())) for l in open(path)]
    lvl = 0
    for n, v in ch:
        if n <= start:
            lvl = v & 1
    first = lvl
    edges = []
    for n, v in ch:
        if start < n < end and (v & 1) != lvl:
            lvl = v & 1
            edges.append((n - start, lvl))
    if end is None:
        pass
    return edges, first


if __name__ == "__main__":
    args = sys.argv[1:]
    exp = None
    if "--expect" in args:
        i = args.index("--expect")
        exp = [it["msg"] for it in json.load(open(args[i + 1]))]
        del args[i:i + 2]
    path, start = args[0], int(args[1])
    end = int(args[2]) if len(args) > 2 else None
    if end is None:
        last = int(open(path).read().split("\n")[-2].split()[0])
        end = last + 1
    edges, first = load_trace(path, start, end)
    msgs, errs, stats = decode(edges, first, end - start)
    print("messages:", len(msgs), "errors:", errs or "none")
    for k, v in stats.items():
        if v:
            print(f"  {k}: min {min(v)} max {max(v)} n {len(v)}")
    if exp is not None:
        print("MATCH" if msgs == exp and not errs else "MISMATCH")
        if msgs != exp:
            print("got ", msgs)
            print("want", exp)
