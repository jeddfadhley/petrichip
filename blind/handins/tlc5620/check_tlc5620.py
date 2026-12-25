"""Independent decoder + timing checker for a run_handin trace (TASK.md rules).

    python3 handin/tlc5620/check_tlc5620.py MSGS.json TRACE.txt
"""
import json
import sys

CLK, DATA, LOAD, LDAC = 8, 9, 10, 11


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split()))
          for l in open(trace_path) if l.strip()]
    errs = []
    bit = lambda v, p: v >> p & 1
    # expand into per-pin edge lists
    prev = ch[0][1]
    last_data_change = 0
    falls, rises = [], []
    last_fall = None
    load_fall = load_rise = None
    bits, words = [], []
    pending_check_tv = None   # (fall clock) waiting to see DATA not change for 3 clocks
    for t, v in ch[1:]:
        d = v ^ prev
        if bit(v, LDAC):
            errs.append(f"{t}: LDAC high")
        if bit(d, DATA):
            if falls and t - falls[-1] < 3:
                errs.append(f"{t}: tv violated ({t - falls[-1]} clk after fall)")
            last_data_change = t
        if bit(d, CLK):
            if bit(v, CLK):  # rise
                if rises and t - rises[-1] < 50:
                    errs.append(f"{t}: rise period {t - rises[-1]}")
                if falls and t - falls[-1] < 3:
                    errs.append(f"{t}: tw(CLKL) {t - falls[-1]}")
                rises.append(t)
            else:            # fall
                if falls and t - falls[-1] < 50:
                    errs.append(f"{t}: fall period {t - falls[-1]}")
                if rises and t - rises[-1] < 3:
                    errs.append(f"{t}: tw(CLKH) {t - rises[-1]}")
                if t - last_data_change < 3:
                    errs.append(f"{t}: tsu(DATA) {t - last_data_change}")
                if not bit(v, LOAD):
                    errs.append(f"{t}: CLK fall while LOAD low")
                if load_rise is not None and t - load_rise < 3:
                    errs.append(f"{t}: tsu(LOAD-CLK) {t - load_rise}")
                falls.append(t)
                bits.append(bit(v, DATA))
        if bit(d, LOAD):
            if not bit(v, LOAD):
                if falls and t - falls[-1] < 3:
                    errs.append(f"{t}: tsu(CLK-LOAD) {t - falls[-1]}")
                load_fall = t
                words.append(bits[-11:] if len(bits) >= 11 else None)
                if len(bits) != 11:
                    errs.append(f"{t}: LOAD fall after {len(bits)} bits")
                bits = []
            else:
                if load_fall is not None and t - load_fall < 13:
                    errs.append(f"{t}: tw(LOAD) {t - load_fall}")
                if load_fall is None:
                    bits = []   # initial LOAD rise at net load: start of bus
                load_rise = t
        prev = v
    if bit(prev, LOAD) == 0:
        errs.append("ends with LOAD low")
    got = []
    for w in words:
        if w is None:
            got.append(None)
            continue
        a = w[0] * 2 + w[1]
        val = int("".join(map(str, w[3:])), 2)
        got.append({"dac": a, "rng": w[2], "value": val})
    exp = [{"dac": m["dac"], "rng": m["rng"], "value": m["value"]} for m in msgs]
    if got != exp:
        errs.append(f"decoded {got}\n expected {exp}")
    print(f"{len(words)} words decoded, {len(falls)} CLK falls, last change at {ch[-1][0]}")
    print("OK" if not errs else "ERRORS:\n" + "\n".join(errs[:30]))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
