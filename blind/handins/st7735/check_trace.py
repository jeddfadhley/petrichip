"""Independent-ish checker for ST7735 4-line serial write traces (TASK.md).

    python3 check_trace.py MSGS.json TRACE.txt

Decodes CSX=pin 8, SCL=9, SDA=10, D/CX=11 from a run_handin.py trace and checks
the byte framing and every timing limit of TASK.md at 20 ns per clock.
"""
import json
import sys

NS = 20
CSX, SCL, SDA, DCX = 8, 9, 10, 11


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = []
    for line in open(trace_path):
        c, v = line.split()
        ch.append((int(c), int(v, 16)))
    errs = []
    last = {p: (0, ch[0][1] >> p & 1) for p in (CSX, SCL, SDA, DCX)}   # time of last change
    prev = ch[0][1]
    win = False                     # CSX low window that began with a fall
    csx_fall = csx_rise = None
    bits, byte, dcs, nbits = [], 0, set(), 0
    rises, falls = [], []
    last_rise = None
    pending_hold = []               # (pin, rise time) needing hold check
    out = []                        # (dc, byte)
    in_byte = False                 # from first rise to falling edge after 8th rise
    eighth_rise = False
    for t, v in ch[1:]:
        changed = {p for p in (CSX, SCL, SDA, DCX) if (v ^ prev) >> p & 1}
        # hold checks: any change of SDA/DCX must be >= 10 ns after last rise
        for p in (SDA, DCX):
            if p in changed and last_rise is not None and win and (t - last_rise) * NS < 10:
                errs.append(f"{t}: pin {p} hold {(t-last_rise)*NS} ns")
        if DCX in changed and in_byte:
            errs.append(f"{t}: D/CX changed inside a byte")
        csx = v >> CSX & 1
        scl = v >> SCL & 1
        if CSX in changed:
            if csx == 0:
                if csx_rise is not None and (t - csx_rise) * NS < 40:
                    errs.append(f"{t}: tCHW {(t-csx_rise)*NS} ns")
                win, csx_fall, nbits = True, t, 0
                rises, falls = [], []
            else:
                if win and nbits % 8:
                    errs.append(f"{t}: CSX rose inside a byte ({nbits % 8} bits)")
                if win and last_rise is not None and rises and (t - rises[-1]) * NS < 15:
                    errs.append(f"{t}: tCSH {(t-rises[-1])*NS} ns")
                win, csx_rise = False, t
                in_byte = False
        if SCL in changed:
            if scl == 1:
                if csx == 0 and not win:
                    errs.append(f"{t}: SCL rise in CSX low without a falling edge")
                if win:
                    if not rises and (t - csx_fall) * NS < 15:
                        errs.append(f"{t}: tCSS {(t-csx_fall)*NS} ns")
                    if rises and (t - rises[-1]) * NS < 66:
                        errs.append(f"{t}: tSCYCW rise {(t-rises[-1])*NS} ns")
                    if falls and (t - falls[-1]) * NS < 15:
                        errs.append(f"{t}: tSLW {(t-falls[-1])*NS} ns")
                    for p in (SDA, DCX):
                        if p in changed or (t - last[p][0]) * NS < 10:
                            errs.append(f"{t}: pin {p} setup {(t-last[p][0])*NS} ns")
                    rises.append(t)
                    last_rise = t
                    b = v >> SDA & 1
                    if nbits % 8 == 0:
                        byte, dcs, in_byte = 0, set(), True
                    byte = byte << 1 | b
                    dcs.add(v >> DCX & 1)
                    nbits += 1
                    if nbits % 8 == 0:
                        if len(dcs) != 1:
                            errs.append(f"{t}: D/CX not constant in byte")
                        out.append((dcs.pop(), byte))
                        eighth_rise = True
            else:
                if win:
                    if falls and (t - falls[-1]) * NS < 66:
                        errs.append(f"{t}: tSCYCW fall {(t-falls[-1])*NS} ns")
                    if rises and (t - rises[-1]) * NS < 15:
                        errs.append(f"{t}: tSHW {(t-rises[-1])*NS} ns")
                    falls.append(t)
                    if eighth_rise:
                        in_byte, eighth_rise = False, False
        for p in changed:
            last[p] = (t, v >> p & 1)
        prev = v
    end = ch[-1][0]
    # rebuild messages
    got = []
    for dc, b in out:
        if dc == 0:
            got.append({"cmd": b, "data": []})
        elif not got:
            errs.append("parameter before any command")
        else:
            got[-1]["data"].append(b)
    want = [{"cmd": m["cmd"], "data": list(m.get("data", []))} for m in msgs]
    if got != want:
        for i, (g, w) in enumerate(zip(got, want)):
            if g != w:
                errs.append(f"message {i}: got {g} want {w}")
                break
        if len(got) != len(want):
            errs.append(f"{len(got)} messages decoded, {len(want)} sent")
    print(f"{len(out)} bytes, {len(got)} messages decoded, last pin change at clock {end}")
    print("final pins: CSX", prev >> CSX & 1, "SCL", prev >> SCL & 1)
    for e in errs[:20]:
        print("ERROR", e)
    print("OK" if not errs else f"{len(errs)} errors")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
