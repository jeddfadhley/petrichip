"""Independent check of a run_handin.py trace against TASK.md's UART limits.

    python3 handin/uart/check_uart.py TRACE.txt MSGS.json

Decodes pin 8 (bit 8 of the trace value) as 8N1, LSB first, and checks:
idle mark >= 429.7 clocks before the first start, one Tb in [429.7, 445.2]
fitting every edge inside the character within 2 clocks, stop mark from
9*Tb for >= 427.7 clocks, the decoded bytes equal the messages, the
recording ends at mark.
"""
import json
import sys


def main(trace, msgs_path):
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split()))
          for l in open(trace)]
    end = int(sys.argv[3]) if len(sys.argv) > 3 else ch[-1][0] + 1
    # level changes of pin 8
    ev, last = [], None
    for t, v in ch:
        b = v >> 8 & 1
        if b != last:
            ev.append((t, b))
            last = b
    want = [b for it in json.load(open(msgs_path)) for b in it["msg"]]
    lvl = lambda t: max((b for tt, b in ev if tt <= t), default=None)  # noqa
    problems, got = [], []
    i = 0
    if ev[0][1] != 1 and ev[0][0] == 0:
        pass
    prev_mark_from = None
    # find start falls
    k = 0
    starts_ok = True
    while k < len(ev):
        t, b = ev[k]
        if b != 0:
            prev_mark_from = t
            k += 1
            continue
        # falling edge at t: a start element
        if prev_mark_from is None:
            problems.append(f"line low at {t} without prior mark")
            k += 1
            continue
        if not got and t - prev_mark_from < 429.7:
            problems.append(f"idle before first start only {t - prev_mark_from}")
        f = t
        # edges inside the character
        inside = []
        j = k + 1
        tb_guess = 434.03
        while j < len(ev) and ev[j][0] < f + 9 * 445.2 + 2:
            inside.append(ev[j][0] - f)
            j += 1
        # find Tb fitting
        best, besterr = None, None
        for x in range(4297, 4453):
            tb = x / 10
            cand = [d for d in inside if d < 9 * tb - 2]
            err = max((abs(d - round(d / tb) * tb) for d in cand), default=0)
            key = (err, abs(tb - 434.03))
            if err <= 2 and (best is None or key < besterr):
                best, besterr = tb, key
        if best is None:
            problems.append(f"char at {f}: no Tb fits edges {inside[:10]}")
            break
        tb = best
        # sample in mid bits
        def level_at(tt):
            l = None
            for et, eb in ev:
                if et <= tt:
                    l = eb
                else:
                    break
            return l
        if level_at(f + tb / 2) != 0:
            problems.append(f"char at {f}: start not low")
        byte = 0
        for n in range(8):
            byte |= level_at(f + tb * (1.5 + n)) << n
        got.append(byte)
        # stop: mark from 9Tb for >= 427.7
        stop_from = f + 9 * tb
        # next fall after stop_from - 2
        nxt = [et for et, eb in ev if eb == 0 and et > f + 9 * tb - 2]
        nf = nxt[0] if nxt else end
        if level_at(stop_from + 3) != 1:
            problems.append(f"char at {f}: stop not mark")
        if nf - stop_from < 429.7 - 2:
            problems.append(f"char at {f}: stop only {nf - stop_from}")
        # advance to the next fall
        k = next((q for q in range(len(ev)) if ev[q][0] == nf and ev[q][1] == 0), len(ev))
        prev_mark_from = None if k >= len(ev) else ev[k - 1][0]
    if ev[-1][1] != 1:
        problems.append("recording does not end at mark")
    if got != want:
        problems.append(f"bytes differ: got {len(got)} want {len(want)}; "
                        f"first diff at {next((i for i,(a,b) in enumerate(zip(got,want)) if a!=b), min(len(got),len(want)))}")
    print(f"{len(got)} characters decoded, {end} clocks recorded")
    print("OK" if not problems else "PROBLEMS:\n  " + "\n  ".join(problems))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
