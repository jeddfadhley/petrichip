"""Decode a run_handin.py trace of pin 8 as 14443-A modified Miller (TASK.md)
and compare with the messages.  python3 check_trace.py TRACE MSGS.json
Written from TASK.md only; it does not use the net or its constants."""
import json
import sys

CLK = 50e6
FC0, TOL = 13.56e6, 7e3


def main(trace, msgs_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = [(int(a), int(b, 16) >> 8 & 1) for a, b in (l.split() for l in open(trace))]
    end = ch[-1][0]
    errs = []
    falls, pauses = [], []
    level, t_last = ch[0][1], ch[0][0]
    if level != 1:
        errs.append("line not high at clock 0")
    for t, v in ch[1:]:
        if v == level:
            continue
        if v == 0:
            tf = t
        else:
            pauses.append((tf, t - tf))
        level = v
    if level == 0:
        errs.append("line low at end")
    # pause lengths
    for tf, ln in pauses:
        lo, hi = 28 / FC0 * CLK, 40.5 / FC0 * CLK
        # accept anywhere in tolerance band of fc
        lo, hi = 28 / (FC0 + TOL) * CLK - 1, 40.5 / (FC0 - TOL) * CLK + 1
        if not lo <= ln <= hi:
            errs.append(f"pause at {tf} lasts {ln} clocks")
    starts = [p[0] for p in pauses]
    hb_nom = 64 / FC0 * CLK
    # split into frames: a new frame starts after a gap > 3 bit durations
    frames, cur = [], []
    for t in starts:
        if cur and t - cur[-1] > 3.2 * 2 * hb_nom:
            frames.append(cur)
            cur = []
        cur.append(t)
    if cur:
        frames.append(cur)
    if frames and frames[0][0] < 2 * 2 * hb_nom:
        errs.append("first S too early")
    decoded = []
    for fi, fr in enumerate(frames):
        t0 = fr[0]
        offs = [t - t0 for t in fr]
        # n per pause from nominal, then check one fc fits all within +-1 clock
        ns = [round(o / hb_nom) for o in offs]
        ok_fc = None
        for k in range(-1400, 1401):
            fc = FC0 + k * 5.0
            hb = 64 / fc * CLK
            if all(abs(o - n * hb) <= 1.0 for o, n in zip(offs, ns)):
                ok_fc = fc
                break
        if ok_fc is None:
            errs.append(f"frame {fi}: no fc fits the pause grid")
        slots = set(ns)
        ncells = max(ns) // 2 + 4
        cells = []
        for i in range(ncells):
            a, b = 2 * i in slots, 2 * i + 1 in slots
            if a and b:
                errs.append(f"frame {fi}: two pauses in cell {i}")
            cells.append("Z" if a else "X" if b else "Y")
        if cells[0] != "Z":
            errs.append(f"frame {fi}: S not Z")
        bits, prev = [], "Z"
        i = 1
        while True:
            c = cells[i]
            if c == "X":
                bits.append(1)
            elif c == "Z":
                if prev == "X":
                    errs.append(f"frame {fi}: Z after X (cell {i})")
                bits.append(0)
            else:
                if prev == "X":
                    bits.append(0)
                else:
                    break
            prev = c
            i += 1
        if not bits or bits[-1] != 0:
            errs.append(f"frame {fi}: no E")
        bits = bits[:-1]
        last_kind = cells[i - 1]
        last_pause = fr[-1]
        nxt = frames[fi + 1][0] if fi + 1 < len(frames) else None
        need = (4 if ns[-1] % 2 == 0 else 4.5) * 2 * hb_nom
        if nxt is not None and nxt - last_pause < need - 1:
            errs.append(f"frame {fi}: gap to next S only {nxt - last_pause}")
        decoded.append(bits)
    # compare
    if len(decoded) != len(msgs):
        errs.append(f"{len(decoded)} frames, {len(msgs)} messages")
    for k, (bits, m) in enumerate(zip(decoded, msgs)):
        if "short" in m:
            exp = [m["short"] >> j & 1 for j in range(7)]
        else:
            exp = []
            for b in m["data"]:
                bb = [b >> j & 1 for j in range(8)]
                exp += bb + [1 - sum(bb) % 2]
        if bits != exp:
            errs.append(f"frame {k}: decoded {len(bits)} bits differ from message")
    print(f"{len(pauses)} pauses, {len(frames)} frames, recording {end} clocks")
    for e in errs[:30]:
        print("ERR", e)
    print("OK" if not errs else f"{len(errs)} errors")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
