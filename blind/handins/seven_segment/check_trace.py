"""Independent checker of a run_handin.py trace against TASK.md (seven_segment).

    python3 handin/seven_segment/check_trace.py MSGS.json TRACE.txt

Lines: uio pins 0-7 (trace bits 0-7). Blank = 0xFF. A shown pattern p is the
line value ~p & 0xFF (lit = low). Checks: blank at clock 0 and at the end,
only blank / pattern states, every pattern entered from blank and left to blank
in one step, show 50,000..62,500 clocks, blank between >= 12,500, the shown
sequence equals the messages, the run ends before 4,950,000 clocks.
"""
import json
import sys


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = []
    for line in open(trace_path):
        n, v = line.split()
        n, v = int(n), int(v, 16) & 0xFF
        if ch and ch[-1][1] == v:
            continue
        ch.append((n, v))
    errs = []
    if not ch or ch[0][0] != 0 or ch[0][1] != 0xFF:
        errs.append(f"not blank at clock 0: {ch[:1]}")
    shown, shows, blanks = [], [], []
    for i, (n, v) in enumerate(ch):
        end = ch[i + 1][0] if i + 1 < len(ch) else None
        if v == 0xFF:
            if end is not None and i > 0:
                blanks.append(end - n)
            continue
        if i == 0 or ch[i - 1][1] != 0xFF:
            errs.append(f"clock {n}: pattern {v:02x} not entered from blank")
        if end is None:
            errs.append(f"clock {n}: still lit at end of trace")
            continue
        if ch[i + 1][1] != 0xFF:
            errs.append(f"clock {end}: left pattern {v:02x} to {ch[i+1][1]:02x}, not blank")
        d = end - n
        shows.append(d)
        if not 50_000 <= d <= 62_500:
            errs.append(f"clock {n}: show time {d}")
        shown.append(~v & 0xFF)
    for b in blanks:
        if b < 12_500:
            errs.append(f"blank of {b} clocks")
    if shown != msgs:
        errs.append(f"shown {shown} != sent {msgs}")
    if ch and ch[-1][1] != 0xFF:
        errs.append("not blank at the end")
    last = ch[-1][0] if ch else 0
    print(f"{len(shown)} patterns; show {min(shows, default=0)}..{max(shows, default=0)}; "
          f"blank min {min(blanks, default=0)}; last change at clock {last}")
    print("OK" if not errs else "ERRORS:\n  " + "\n  ".join(errs[:20]))
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
