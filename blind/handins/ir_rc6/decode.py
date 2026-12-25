"""Independent-ish RC-6 mode 0 checker for a run_handin trace (pin 8).

python3 decode.py TRACE MSGS.json
Checks: idle low, every mark/space a whole number of t within +-10%,
frame structure, payload equals messages, silence >= 6t*0.9,
frame start spacing >= 240t*0.9, one frame per message.
"""
import json
import sys

T = 50e6 * 16 / 36000.0      # clocks per t


def main(trace, msgs):
    ch = [(int(a), int(b, 16) >> 8 & 1) for a, b in (l.split() for l in open(trace))]
    end = ch[-1][0] + int(20 * T)   # line idles low after the trace
    msgs = [m["msg"] for m in json.load(open(msgs))]
    # segments (level, start, length)
    segs = []
    lvl, st = ch[0][1], ch[0][0]
    for c, v in ch[1:]:
        if v != lvl:
            segs.append((lvl, st, c - st))
            lvl, st = v, c
    segs.append((lvl, st, end - st))
    assert segs[0][0] == 0, "line does not start low"
    errs = []
    frames = []
    i = 1
    while i < len(segs):
        lv, s, ln = segs[i]
        assert lv == 1
        # collect a frame: halves expanded
        halves = []
        start = s
        j = i
        worst = 0
        while j < len(segs):
            lv, s2, ln = segs[j]
            n = round(ln / T)
            if lv == 0 and n > 8:      # silence: end of frame
                break
            dev = abs(ln - n * T) / (n * T)
            worst = max(worst, dev)
            if dev > 0.10:
                errs.append(f"seg at {s2} len {ln} = {ln/T:.3f}t off")
            halves += [lv] * n
            j += 1
        frame_end = segs[j][1] if j < len(segs) else end
        silence = segs[j][2] if j < len(segs) else 0
        # last half may be a space merged into silence
        if len(halves) % 2 == 1 or len(halves) < 52:
            pass
        while len(halves) < 52:
            halves.append(0)
        h = halves
        ok = h[:6] == [1] * 6 and h[6:8] == [0, 0]
        def bit(k):  # normal bit at half index k
            a, b = h[k], h[k + 1]
            if a == b:
                errs.append(f"frame {len(frames)}: bad biphase at half {k}")
            return a
        sb = bit(8)
        mode = [bit(10), bit(12), bit(14)]
        tr = h[16]
        if not (h[16] == h[17] and h[18] == h[19] and h[16] != h[18]):
            errs.append(f"frame {len(frames)}: bad trailer")
        val = 0
        for k in range(16):
            val = val << 1 | bit(20 + 2 * k)
        if len(halves) != 52:
            errs.append(f"frame {len(frames)}: {len(halves)} halves")
        if not ok or sb != 1 or mode != [0, 0, 0]:
            errs.append(f"frame {len(frames)}: bad header")
        frames.append(dict(start=start, end=frame_end, silence=silence,
                           msg={"address": val >> 8, "command": val & 0xFF, "toggle": tr},
                           worst=worst))
        i = j + 1
    for k, f in enumerate(frames):
        if k + 1 < len(frames):
            sp = frames[k + 1]["start"] - f["start"]
            if sp < 0.9 * 240 * T:
                errs.append(f"frame {k}: spacing {sp/T:.1f}t")
            if f["silence"] < 0.9 * 6 * T:
                errs.append(f"frame {k}: silence {f['silence']/T:.1f}t")
        print(k, f["start"], f"len {(f['end']-f['start'])/T:.3f}t",
              f"worst dev {f['worst']*100:.3f}%", f["msg"],
              f"next {(frames[k+1]['start']-f['start'])/T:.2f}t" if k + 1 < len(frames) else "")
    got = [f["msg"] for f in frames]
    want = [{k: int(m[k]) for k in ("address", "command", "toggle")} for m in msgs]
    if got != want:
        errs.append(f"messages differ: got {len(got)} want {len(want)}")
        for g, w in zip(got, want):
            if g != w:
                errs.append(f"  {g} != {w}")
    print("ERRORS:" if errs else "ALL OK", *errs, sep="\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
