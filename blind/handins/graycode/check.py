"""My own checker for the graycode hand-in (not used by handin.py).

    python3 handin/graycode/check.py MSGS.json TRACE.txt

Decodes A = bit 8, B = bit 9 of the run_handin trace, written from TASK.md:
Gray order +1: 00 -> 10 -> 11 -> 01 -> 00 (A,B). Checks: starts 00, never
both lines on one clock, every edge a legal +-1 step, the step sequence is
exactly the messages' counts in order, every state (edge to edge) >= 500
clocks, the final state = sum mod 4, the recording <= 12,000,000 clocks.
"""
import json
import sys

FWD = {(0, 0): (1, 0), (1, 0): (1, 1), (1, 1): (0, 1), (0, 1): (0, 0)}
BWD = {v: k for k, v in FWD.items()}


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    rows = [l.split() for l in open(trace_path) if l.strip()]
    ch = [(int(c), int(v, 16)) for c, v in rows]
    errs = []
    ab = lambda v: (v >> 8 & 1, v >> 9 & 1)
    if ch[0][0] != 0 or ab(ch[0][1]) != (0, 0):
        errs.append(f"start not 00 at clock 0: {ch[0]}")
    cur = ab(ch[0][1])
    steps, times = [], []
    for c, v in ch[1:]:
        new = ab(v)
        if new == cur:
            continue
        if new[0] != cur[0] and new[1] != cur[1]:
            errs.append(f"both lines change at clock {c}")
        elif FWD[cur] == new:
            steps.append(+1)
        elif BWD[cur] == new:
            steps.append(-1)
        times.append(c)
        cur = new
    want = [1 if m > 0 else -1 for m in msgs for _ in range(abs(m))]
    if steps != want:
        i = next((k for k, (a, b) in enumerate(zip(steps, want)) if a != b), min(len(steps), len(want)))
        errs.append(f"step sequence differs at step {i}: got {len(steps)} steps, want {len(want)}")
    widths = [b - a for a, b in zip(times, times[1:])]
    if widths and min(widths) < 500:
        errs.append(f"state shorter than 500 clocks: {min(widths)}")
    pos = sum(msgs) % 4
    final = [(0, 0), (1, 0), (1, 1), (0, 1)][pos]
    if cur != final:
        errs.append(f"final state {cur}, want {final}")
    if ch[-1][0] > 12_000_000:
        errs.append(f"recording too long: last change at {ch[-1][0]}")
    print(f"{len(msgs)} msgs, {len(steps)} edges, widths min {min(widths) if widths else '-'} "
          f"max {max(widths) if widths else '-'}, first edge at {times[0] if times else '-'}, "
          f"last edge at {times[-1] if times else '-'}")
    print("OK" if not errs else "FAIL:\n  " + "\n  ".join(errs))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
