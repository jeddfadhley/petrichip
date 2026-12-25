"""Independent PS/2 device-to-host checker, written from TASK.md.

    python3 check_ps2.py TRACE.txt MSGS.json

TRACE: lines "<clock> <hex>" from kit/run_handin.py --trace (bit 0 Clock,
bit 1 Data). Decodes frames and checks every TASK.md timing limit (1 us = 50
clocks), parity, start/stop, idle levels, and the bytes against MSGS.json.
"""
import json
import sys

US = 50


def load(path):
    ch = []
    for line in open(path):
        t, v = line.split()
        ch.append((int(t), int(v, 16)))
    return ch


def check(changes, msgs, end_clock=None):
    errs = []
    # events: (time, clk, dat) after each change of clk or dat
    ev = []
    last = None
    for t, v in changes:
        c, d = v & 1, v >> 1 & 1
        if (c, d) != last:
            ev.append((t, c, d))
            last = (c, d)
    if not ev or ev[0][0] != 0:
        errs.append("trace does not start at clock 0")
    if ev[0][1:] != (1, 1):
        errs.append(f"lines not idle high at clock 0: {ev[0]}")
    want = [b for m in msgs for b in m]
    got = []
    in_frame = False
    last_rise = 0          # since recording start for the first frame
    last_fall = None
    last_dat_change = None
    pulses = []            # in a frame: list of data bits at falling edges
    prev = ev[0]
    for t, c, d in ev[1:]:
        pc, pd = prev[1], prev[2]
        if c != pc and d != pd:
            errs.append(f"{t}: Clock and Data change on the same clock")
        if d != pd:
            # data transition
            if c == 0 or pc == 0:
                errs.append(f"{t}: Data changes while Clock low")
            if not in_frame:
                if d == 0 and c == 1:
                    if t - last_rise < 50 * US:
                        errs.append(f"{t}: start only {(t-last_rise)/US:.1f} us after last rise")
                    in_frame = True
                    pulses = []
                    last_fall_in_frame = None
                else:
                    errs.append(f"{t}: Data change outside a frame (d={d})")
            else:
                if last_dat_change is not None and last_dat_change > last_rise and pulses:
                    errs.append(f"{t}: second Data change in one Clock-high phase")
                if pulses and t - last_rise < 5 * US:
                    errs.append(f"{t}: T2 {(t-last_rise)/US:.1f} us < 5")
                if len(pulses) >= 11:
                    errs.append(f"{t}: Data change after the 11th pulse")
            last_dat_change = t
            pending_t1 = t
        if c != pc:
            if c == 0:  # falling
                if not in_frame:
                    errs.append(f"{t}: Clock pulse outside a frame")
                else:
                    if last_dat_change is not None and last_dat_change > (last_fall or -1) and \
                            (not pulses or last_dat_change > last_rise):
                        t1 = t - last_dat_change
                        if not (5 * US <= t1 <= 25 * US):
                            errs.append(f"{t}: T1 {t1/US:.1f} us")
                    if pulses:
                        hi = t - last_rise
                        if not (30 * US <= hi <= 50 * US):
                            errs.append(f"{t}: Clock high {hi/US:.1f} us")
                        per = t - last_fall
                        if not (60 * US <= per <= 100 * US):
                            errs.append(f"{t}: period {per/US:.1f} us")
                    pulses.append(d)
                last_fall = t
            else:  # rising
                if last_fall is not None:
                    lo = t - last_fall
                    if not (30 * US <= lo <= 50 * US):
                        errs.append(f"{t}: Clock low {lo/US:.1f} us")
                last_rise = t
                if in_frame and len(pulses) == 11:
                    bits = pulses
                    if bits[0] != 0:
                        errs.append(f"{t}: start bit 1")
                    if sum(bits[1:10]) % 2 != 1:
                        errs.append(f"{t}: parity not odd")
                    if bits[10] != 1:
                        errs.append(f"{t}: stop bit 0")
                    got.append(sum(b << i for i, b in enumerate(bits[1:9])))
                    in_frame = False
                    if d != 1:
                        errs.append(f"{t}: Data low after stop")
        prev = (t, c, d)
    if in_frame:
        errs.append("trace ends inside a frame")
    if prev[1:] != (1, 1):
        errs.append("bus not idle at end")
    if got != want:
        errs.append(f"bytes differ: got {len(got)} want {len(want)}; "
                    f"first diff at {next((i for i,(a,b) in enumerate(zip(got,want)) if a!=b), min(len(got),len(want)))}")
    return got, errs


if __name__ == "__main__":
    ch = load(sys.argv[1])
    msgs = [it["msg"] for it in json.load(open(sys.argv[2]))]
    got, errs = check(ch, msgs)
    print(f"{len(got)} frames decoded")
    for e in errs[:30]:
        print("ERR", e)
    print("OK" if not errs else f"{len(errs)} errors")
    sys.exit(1 if errs else 0)
