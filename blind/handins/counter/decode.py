"""My own checker of a run_handin trace against TASK.md (not the judge).
CP = pin 8 (trace bit 8), /MR = pin 9 (trace bit 9).
usage: python3 handin/counter/decode.py TRACE MSGS.json"""
import json
import sys


def main(trace, msgs):
    want = [it["msg"] for it in json.load(open(msgs))]
    ch = []
    for line in open(trace):
        t, v = line.split()
        ch.append((int(t), int(v, 16)))
    errs, counts = [], []
    cp, mr = ch[0][1] >> 8 & 1, ch[0][1] >> 9 & 1
    if cp:
        errs.append("CP high at clock 0")
    t_cp = t_mr = 0            # clock of the last change of each line
    t_mr_hi = None             # clock /MR last went HIGH
    cnt = None                 # pulses since last clear (None: no clear yet)
    mins = {"cp_hi": 1 << 30, "cp_lo": 1 << 30, "mr_lo": 1 << 30, "rec": 1 << 30, "period": 0}
    last_rise = None
    for t, v in ch[1:]:
        ncp, nmr = v >> 8 & 1, v >> 9 & 1
        if nmr != mr:
            if nmr == 0:                       # clear asserted
                if cp:
                    errs.append(f"{t}: /MR falls while CP high (allowed, noted)")
                if cnt is not None:
                    counts.append(cnt)
                cnt = 0
                last_rise = None
            else:
                if t_mr and t > 0:
                    mins["mr_lo"] = min(mins["mr_lo"], t - t_mr)
                t_mr_hi = t
            t_mr = t
        if ncp != cp:
            w = t - t_cp
            mins["cp_lo" if ncp else "cp_hi"] = min(mins["cp_lo" if ncp else "cp_hi"], w)
            if ncp:                            # rising edge
                if not nmr:
                    errs.append(f"{t}: CP rise while /MR low")
                if t_mr_hi is not None:
                    rec = t - t_mr_hi
                    if cnt == 0:
                        mins["rec"] = min(mins["rec"], rec)
                    if rec < 1:
                        errs.append(f"{t}: CP rise {rec} clocks after /MR release")
                if cnt is None:
                    errs.append(f"{t}: CP rise before any clear")
                else:
                    cnt += 1
                if last_rise is not None:
                    mins["period"] = max(mins["period"], t - last_rise)
                last_rise = t
            t_cp = t
        cp, mr = ncp, nmr
    if cnt is not None:
        counts.append(cnt)
    if counts != want:
        bad = [i for i in range(max(len(counts), len(want)))
               if i >= len(counts) or i >= len(want) or counts[i] != want[i]]
        errs.append(f"counts differ, first at message {bad[0]}: "
                    f"got {counts[bad[0]] if bad[0] < len(counts) else None}, "
                    f"want {want[bad[0]] if bad[0] < len(want) else None} "
                    f"({len(counts)} clears, {len(want)} messages)")
    end = ch[-1][0]
    if end > 10_000_000:
        errs.append("last change after 10M clocks")
    print(f"last change at clock {end}, {len(counts)} clears; min widths (clocks): "
          f"CP high {mins['cp_hi']}, CP low {mins['cp_lo']}, /MR low {mins['mr_lo']}, "
          f"/MR->CP recovery {mins['rec']}; longest rise-to-rise inside a message {mins['period']}")
    print("OK" if not errs else "\n".join(errs[:20]))
    return not errs


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1], sys.argv[2]) else 1)
