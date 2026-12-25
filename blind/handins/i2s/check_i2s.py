"""My own I2S checker, written from TASK.md: decode a run_handin trace and
check every rule the judge names. Usage:
    python3 handin/i2s/check_i2s.py MSGS.json TRACE.txt
"""
import json
import sys

SCK, WS, SD = 8, 9, 10


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split()))
          for l in open(trace_path)]
    end = ch[-1][0] + 1
    lv = []                         # per clock value
    for i, (t, v) in enumerate(ch):
        nxt = ch[i + 1][0] if i + 1 < len(ch) else end
        lv += [v] * (nxt - t)
    bit = lambda c, p: lv[c] >> p & 1  # noqa: E731
    errs = []
    rises = [c for c in range(1, len(lv)) if bit(c, SCK) and not bit(c - 1, SCK)]
    falls = [c for c in range(1, len(lv)) if not bit(c, SCK) and bit(c - 1, SCK)]
    nfr = sum(len(m) for m in msgs)
    if len(rises) != 1 + 64 * nfr:
        errs.append(f"{len(rises)} rising edges, want {1 + 64 * nfr}")
    if bit(len(lv) - 1, SCK):
        errs.append("SCK high at the end")
    # message boundaries: rise index after which a pause is allowed
    bounds, k = set(), 0
    for m in msgs:
        k += 64 * len(m)
        bounds.add(k)
    pauses = set()
    for i in range(1, len(rises)):
        p = rises[i] - rises[i - 1]
        if not 15 <= p <= 17:
            if (i - 1) in bounds and p > 17:
                pauses.add(i)
            else:
                errs.append(f"period {p} at rise {i} (clock {rises[i]})")
    # high/low times
    edges = sorted([(c, 1) for c in rises] + [(c, 0) for c in falls])
    for (c0, e0), (c1, e1) in zip(edges, edges[1:]):
        if c1 - c0 < 6:
            errs.append(f"{'high' if e0 else 'low'} time {c1 - c0} at clock {c0}")
    # WS/SD changes
    rs = set(rises)
    import bisect
    for c in range(1, len(lv)):
        d = (lv[c] ^ lv[c - 1]) & (1 << WS | 1 << SD)
        if not d:
            continue
        if c in rs:
            errs.append(f"WS/SD change on rising clock {c}")
        j = bisect.bisect_right(rises, c) - 1
        nxt = j + 1
        if nxt in pauses or j < 0:
            if nxt < len(rises) and rises[nxt] - c < 3:
                errs.append(f"change {rises[nxt] - c} clocks before rise after pause, clock {c}")
        elif c - rises[j] > 11:
            errs.append(f"change {c - rises[j]} clocks after rise, clock {c}")
    # data
    ws = [bit(c, WS) for c in rises]
    sd = [bit(c, SD) for c in rises]
    if ws and ws[0] != 0:
        errs.append("lead period WS not low")
    words = [v for m in msgs for f in m for v in f]
    for wi, v in enumerate(words):
        base = 1 + 32 * wi
        if base + 32 > len(rises):
            errs.append(f"word {wi} missing")
            break
        got = 0
        for b in range(32):
            got = got << 1 | sd[base + b]
            want_ws = (wi % 2) if b < 31 else ((wi + 1) % 2)
            if ws[base + b] != want_ws:
                errs.append(f"word {wi} bit {b}: WS {ws[base + b]}")
        if got != v & 0xFFFFFFFF:
            errs.append(f"word {wi}: got {got:08x} want {v & 0xFFFFFFFF:08x}")
    per = sorted({rises[i] - rises[i - 1] for i in range(1, len(rises)) if i not in pauses})
    print(f"{len(rises)} rises, {len(pauses)} pauses, periods {per}, {len(words)} words")
    for e in errs[:30]:
        print("ERR", e)
    print("OK" if not errs else f"{len(errs)} errors")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
