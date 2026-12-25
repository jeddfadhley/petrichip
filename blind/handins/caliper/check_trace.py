"""Independent checker for a caliper trace, written from TASK.md (not used by
the hand-in).  usage: python3 check_trace.py TRACE MSGS.json"""
import json
import sys

US = 50  # clocks per us at 50 MHz


def main(tr, mj):
    ch = [(int(a), int(b, 16)) for a, b in (l.split() for l in open(tr))]
    msgs = [it["msg"] for it in json.load(open(mj))]
    errs = []
    prev = None
    ev = []
    for t, v in ch:
        c, d = v >> 8 & 1, v >> 9 & 1
        if prev is None:
            if c:
                errs.append("CLK not low at start")
        elif (c, d) != prev:
            ev.append((t, c, d, prev))
        prev = (c, d)
    pulses = []          # [rise, fall, data at rise, time of last DATA change <= rise]
    ld_t = 0
    cur = None
    for t, c, d, (pc, pd) in ev:
        if d != pd:
            if c == 1 and pc == 1:
                errs.append(f"DATA changed while CLK high at {t}")
            if c == 1 and pc == 0:
                errs.append(f"DATA changed on the rising edge at {t}")
            ld_t = t
        if c != pc:
            if c == 1:
                cur = [t, None, d, ld_t]
            else:
                cur[1] = t
                pulses.append(cur)
                cur = None
    if cur is not None:
        errs.append("CLK high at end")
    packets = []
    for p in pulses:
        if packets and p[0] - packets[-1][-1][1] < 1000 * US:
            packets[-1].append(p)
        else:
            packets.append([p])
    if len(packets) != len(msgs):
        errs.append(f"{len(packets)} packets, {len(msgs)} msgs")
    pers, his, los, sets = set(), set(), set(), set()
    for i, (pk, m) in enumerate(zip(packets, msgs)):
        if len(pk) != 24:
            errs.append(f"pkt {i}: {len(pk)} pulses")
            continue
        w = sum(p[2] << k for k, p in enumerate(pk))
        exp = m["counts"] | m["negative"] << 20 | m["inch"] << 23
        if w != exp:
            errs.append(f"pkt {i}: word {w:06x} expected {exp:06x}")
        for k, p in enumerate(pk):
            hi = p[1] - p[0]
            his.add(hi)
            sets.add(p[0] - p[3])
            if not 3 * US <= hi <= 13 * US:
                errs.append(f"pkt {i} bit {k} high {hi}")
            if p[0] - p[3] < 2 * US:
                errs.append(f"pkt {i} bit {k} setup {p[0] - p[3]}")
            if k:
                per, lo = p[0] - pk[k - 1][0], p[0] - pk[k - 1][1]
                pers.add(per)
                los.add(lo)
                if not 10 * US <= per <= 16 * US:
                    errs.append(f"pkt {i} bit {k} period {per}")
                if lo < 3 * US:
                    errs.append(f"pkt {i} bit {k} low {lo}")
        if i:
            gap = pk[0][0] - packets[i - 1][0][0]
            if gap < 18000 * US:
                errs.append(f"pkt {i} start spacing {gap}")
    sp = sorted({packets[i][0][0] - packets[i - 1][0][0] for i in range(1, len(packets))})
    print(f"{len(packets)} packets, first rise at {packets[0][0][0] if packets else None}, "
          f"start spacings {sp}, periods {sorted(pers)}, highs {sorted(his)}, "
          f"lows {sorted(los)}, min setup {min(sets) if sets else None}, last change {ch[-1][0]}")
    print("ERRORS:" if errs else "OK", *errs[:20], sep="\n ")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
