"""Independent decoder of the 6-bit bus, written from TASK.md.

    python3 check_trace.py MSGS.json TRACE.txt

Expands the change list to per-clock samples and checks: idle low before the
first word, CLK edges (latched words), setup (data unchanged on the rise clock
and the one before), hold (no data change on the rise clock... next clock ok),
rise-to-rise >= 3 clocks, high/low width >= 1, and the latched word list equals
each message followed by 0. Prints timing statistics.
"""
import json
import sys


def s6(v):
    return v - 64 if v & 32 else v


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    expect = []
    for m in msgs:
        expect += list(m) + [0]
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split()))
          for l in open(trace_path) if l.strip()]
    # per-clock values of pins 8-14 (bits 8..14)
    end = ch[-1][0] + 1
    vals = []
    for i, (n, v) in enumerate(ch):
        nxt = ch[i + 1][0] if i + 1 < len(ch) else end
        vals += [(v >> 8) & 0x7F] * (nxt - n)
    errs, got, rises = [], [], []
    clk = [v & 1 for v in vals]
    dat = [v >> 1 for v in vals]
    if clk[0] or dat[0]:
        errs.append("not idle low at clock 0")
    last_dchange = None
    for t in range(1, len(vals)):
        if dat[t] != dat[t - 1]:
            last_dchange = t
            if rises and t - rises[-1] < 1:
                errs.append(f"hold violated at {t}")
        if clk[t] and not clk[t - 1]:
            # setup: data at t must equal data at t-1 (no change on the rise clock)
            if dat[t] != dat[t - 1]:
                errs.append(f"setup violated at {t}")
            if rises and t - rises[-1] < 3:
                errs.append(f"rises too close at {t}")
            rises.append(t)
            got.append(s6(dat[t]))
        if not clk[t] and clk[t - 1] and rises and t - rises[-1] < 1:
            errs.append(f"high too short at {t}")
    if clk[-1]:
        errs.append("CLK not low at end")
    if dat[-1]:
        errs.append("data not 0 at end")
    if got != expect:
        errs.append(f"words differ: got {len(got)}, expected {len(expect)}")
        for i, (a, b) in enumerate(zip(got, expect)):
            if a != b:
                errs.append(f"first difference at word {i}: got {a} expected {b}")
                break
    # minimum setup (clocks data stable before rise) and hold (clocks after rise)
    su = hold = 10 ** 9
    for r in rises:
        t = r
        while t > 0 and dat[t - 1] == dat[r]:
            t -= 1
        su = min(su, r - t)
        t = r
        while t + 1 < len(dat) and dat[t + 1] == dat[r]:
            t += 1
        hold = min(hold, t - r + 1)
    gaps = [b - a for a, b in zip(rises, rises[1:])]
    print(f"{len(got)} words latched, {len(expect)} expected; min setup {su} clk,"
          f" min hold {hold} clk, min rise-rise {min(gaps) if gaps else '-'}")
    print("OK" if not errs else "ERRORS:\n  " + "\n  ".join(errs[:20]))
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
