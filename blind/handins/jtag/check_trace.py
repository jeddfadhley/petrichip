"""My own JTAG decoder and timing checker for a run_handin.py trace.

    python3 handin/jtag/check_trace.py MSGS.json TRACE.txt

Written from TASK.md: TCK pin 8, TMS pin 9, TDI pin 10; one sample per clock.
"""
import json
import sys

NEXT = {  # state: (next if TMS=0, next if TMS=1)
    "TLR": ("RTI", "TLR"), "RTI": ("RTI", "SELDR"),
    "SELDR": ("CAPDR", "SELIR"), "CAPDR": ("SHDR", "EX1DR"), "SHDR": ("SHDR", "EX1DR"),
    "EX1DR": ("PADR", "UPDR"), "PADR": ("PADR", "EX2DR"), "EX2DR": ("SHDR", "UPDR"),
    "UPDR": ("RTI", "SELDR"),
    "SELIR": ("CAPIR", "TLR"), "CAPIR": ("SHIR", "EX1IR"), "SHIR": ("SHIR", "EX1IR"),
    "EX1IR": ("PAIR", "UPIR"), "PAIR": ("PAIR", "EX2IR"), "EX2IR": ("SHIR", "UPIR"),
    "UPIR": ("RTI", "SELIR"),
}


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split()))
          for l in open(trace_path)]
    errs = []
    # expand to per-change; work on change points only
    prev = None
    last_rise = last_fall = None
    rises = 0
    state = None          # unknown until reset
    scans, cur = [], None
    states_seen = set()
    min_period = min_hi = min_lo = 10 ** 9
    for k, (t, v) in enumerate(ch):
        tck, tms, tdi = v >> 8 & 1, v >> 9 & 1, v >> 10 & 1
        if prev is not None:
            ptck, ptms, ptdi = prev
            if tck != ptck:
                if tck:   # rising edge at clock t
                    if (tms, tdi) != (ptms, ptdi):
                        errs.append(f"clock {t}: TMS/TDI change with TCK rise")
                    if last_rise is not None:
                        min_period = min(min_period, t - last_rise)
                    if last_fall is not None:
                        min_lo = min(min_lo, t - last_fall)
                    last_rise = t
                    # sample at rising edge: values held at clock t (= prev, unchanged)
                    rises += 1
                    if rises <= 5 and not tms:
                        errs.append(f"rise {rises}: TMS=0 during reset")
                    if rises == 5:
                        state = "TLR"
                    elif state is not None:
                        if state in ("SHDR", "SHIR"):
                            cur[2].append(tdi)
                        state = NEXT[state][tms]
                        states_seen.add(state)
                        if state in ("PADR", "PAIR"):
                            errs.append(f"clock {t}: Pause state")
                        if state in ("CAPDR", "CAPIR"):
                            if cur is not None:
                                errs.append("capture inside scan")
                            cur = ["DR" if state == "CAPDR" else "IR", t, []]
                        if state in ("UPDR", "UPIR"):
                            bits = cur[2]
                            scans.append({"reg": cur[0], "bits": len(bits),
                                          "tdi": sum(b << i for i, b in enumerate(bits))})
                            cur = None
                        if state == "TLR" and rises > 6:
                            errs.append(f"clock {t}: TLR after start")
                else:
                    if last_rise is not None:
                        min_hi = min(min_hi, t - last_rise)
                    last_fall = t
        prev = (tck, tms, tdi)
    if prev[0] != 0:
        errs.append("TCK not low at end")
    if scans != msgs:
        errs.append(f"scans differ: got {len(scans)} want {len(msgs)}")
        for i, (a, b) in enumerate(zip(scans, msgs)):
            if a != b:
                errs.append(f" first diff #{i}: got {a} want {b}")
                break
    print(f"{rises} rising edges, {len(scans)} scans, min period {min_period} clk, "
          f"min high {min_hi}, min low {min_lo}, last change at {ch[-1][0]}")
    if min_period < 5 or min_hi < 2 or min_lo < 2:
        errs.append("timing limit broken")
    print("OK" if not errs else "ERRORS:\n" + "\n".join(errs[:20]))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
