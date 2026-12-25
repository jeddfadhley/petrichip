"""My own decoder for the signature-analysis waveform, written from TASK.md.

    python3 handin/signature/check.py MSGS.json TRACE.txt

Pins: START bit 8, STOP bit 9, CLOCK bit 10, DATA bit 11 of the trace value.
Checks: window rules, DATA bits == message bits, signature per window,
CLOCK high/low >= 3 samples (50 ns), rise-to-rise >= 5 samples (100 ns),
START/STOP (always) and DATA (in a window) unchanged on the rising sample and
the sample before it (stricter than TASK.md), START/STOP/DATA low outside the
windows' active part, whole run < 20,000,000 clocks.
"""
import json
import sys


def sig(bits):
    r = 0
    for b in bits:
        fb = b ^ (r >> 15 & 1) ^ (r >> 11 & 1) ^ (r >> 8 & 1) ^ (r >> 6 & 1)
        r = (r << 1 | fb) & 0xFFFF
    return "".join("0123456789ACFHPU"[r >> s & 15] for s in (12, 8, 4, 0))


def expand(path):
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split())) for l in open(path)]
    return ch


def main():
    msgs = [it["msg"] for it in json.load(open(sys.argv[1]))]
    ch = expand(sys.argv[2])
    end = ch[-1][0] + 1
    vals = []
    for i, (n, v) in enumerate(ch):
        nxt = ch[i + 1][0] if i + 1 < len(ch) else end
        vals.extend([v] * (nxt - n))
    pin = lambda k, b: vals[k] >> b & 1
    errs = []
    windows, cur = [], None
    prev_start = prev_stop = None
    last_rise = last_change = None
    clk_prev = pin(0, 10)
    seen_start_low_since_close = True
    seen_stop_low = False
    edge_count = 0
    for k in range(1, len(vals)):
        c = pin(k, 10)
        if c != clk_prev:
            if last_change is not None and k - last_change < 3:
                errs.append(f"clock {k}: CLOCK pulse of {k - last_change} samples")
            last_change = k
        if c and not clk_prev:
            edge_count += 1
            if last_rise is not None and k - last_rise < 5:
                errs.append(f"clock {k}: rise to rise {k - last_rise}")
            last_rise = k
            for b, nm in ((8, "START"), (9, "STOP")) + (((11, "DATA"),) if cur is not None else ()):
                if not (pin(k, b) == pin(k - 1, b) == pin(k - 2, b)):
                    errs.append(f"clock {k}: {nm} changed near the rising edge")
            s, p, d = pin(k, 8), pin(k, 9), pin(k, 11)
            if cur is None:
                if s and prev_start == 0 and seen_start_low_since_close:
                    if p:
                        errs.append(f"clock {k}: STOP high at opening edge")
                    cur = [d]
                    seen_stop_low = True
                elif s and prev_start is None:
                    errs.append(f"clock {k}: START high at the first edge")
                if not s:
                    seen_start_low_since_close = True
            else:
                if p and prev_stop == 0 and seen_stop_low:
                    windows.append(cur)
                    cur = None
                    seen_start_low_since_close = False
                else:
                    cur.append(d)
            prev_start, prev_stop = s, p
        clk_prev = c
    if cur is not None:
        errs.append("window still open at end")
    if end > 20_000_000:
        errs.append(f"run of {end} clocks")
    if len(windows) != len(msgs):
        errs.append(f"{len(windows)} windows, {len(msgs)} messages")
    for i, (w, m) in enumerate(zip(windows, msgs)):
        n = m["bits"]
        want = [m["data"][j // 8] >> (7 - j % 8) & 1 for j in range(n)]
        if w != want:
            errs.append(f"window {i}: {len(w)} bits, want {n}; first diff at "
                        f"{next((j for j in range(min(len(w), n)) if w[j] != want[j]), min(len(w), n))}")
        elif sig(w) != sig(want):
            errs.append(f"window {i}: signature")
    # all four low before the first rising edge
    first = next(k for k in range(len(vals)) if pin(k, 10))
    if any(vals[k] & 0xF00 for k in range(first)):
        errs.append("pins not low before the first window")
    if vals[-1] & 0xF00:
        errs.append("pins not low at the end")
    print(f"{len(vals)} clocks, {edge_count} rising edges, {len(windows)} windows")
    for i, w in enumerate(windows[:5]):
        print(f"  window {i}: {len(w)} bits, signature {sig(w)}")
    print("OK" if not errs else "ERRORS:\n  " + "\n  ".join(errs[:20]))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
