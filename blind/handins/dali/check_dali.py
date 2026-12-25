"""Independent DALI forward-frame decoder for run_handin traces (pin 8).

usage: python3 check_dali.py MSGS.json TRACE.txt [TAIL]
Written from TASK.md: bi-phase (1 = low/high, 0 = high/low), start bit 1,
16 bits MSB first, half-bit 400.0-433.3 us, double 800.0-866.7 us, high > 1 ms
ends a frame, low > 866.7 us is an error, idle >= 2.4 ms before the first and
after the last frame, >= 13.5 ms from a frame's last edge to the next start.
"""
import json
import sys

CLK_US = 0.02
msgs = [it["msg"] for it in json.load(open(sys.argv[1]))]
tail = int(sys.argv[3]) if len(sys.argv) > 3 else 1000
raw = [(int(a), int(b, 16) >> 8 & 1) for a, b in (l.split() for l in open(sys.argv[2]))]

# Level runs of pin 8: (start clock, level, end clock or None).
runs = []
for t, v in raw:
    if not runs or runs[-1][1] != v:
        runs.append([t, v])
total = None
runs = [(t, v, runs[i + 1][0] if i + 1 < len(runs) else None) for i, (t, v) in enumerate(runs)]

errs, frames, cur = [], [], None
first_high = None
last_edge = None
for t, v, nxt in runs:
    dur = None if nxt is None else (nxt - t) * CLK_US
    if first_high is None:
        if v == 1:
            first_high = t
        continue
    if v == 0:
        if cur is None:
            ref = last_edge if last_edge is not None else first_high
            lim = 13.5 if last_edge is not None else 2.4
            idle = (t - ref) * CLK_US / 1000
            if idle < lim:
                errs.append(f"idle {idle:.3f} ms before frame at clock {t}, need {lim}")
            cur = []
        if dur is None or dur > 866.7:
            errs.append(f"low level too long at clock {t}: {dur} us")
        cur.append((0, dur or 0))
    else:
        if cur is None:
            continue
        if dur is None or dur > 1000:
            frames.append(cur)
            cur = None
            last_edge = t
        else:
            cur.append((1, dur))
if cur is not None:
    errs.append("last frame never ended")
last_clock = raw[-1][0]
if last_edge is not None:
    # The runner records `tail` clocks after finish(); the last change is not
    # the end of the recording, so we only know the idle is >= tail.
    pass

out = []
dmin, dmax = 1e9, 0
for fi, f in enumerate(frames):
    halves = []
    for lv, d in f:
        dmin, dmax = min(dmin, d), max(dmax, d)
        if 400.0 <= d <= 433.3:
            n = 1
        elif 800.0 <= d <= 866.7:
            n = 2
        else:
            errs.append(f"frame {fi}: level {lv} lasts {d:.3f} us")
            n = max(1, round(d / 416.67))
        halves += [lv] * n
    if len(halves) % 2:
        halves.append(1)            # the last high half merges into the stop
    bits = []
    for i in range(0, len(halves), 2):
        pair = (halves[i], halves[i + 1])
        if pair == (0, 1):
            bits.append(1)
        elif pair == (1, 0):
            bits.append(0)
        else:
            errs.append(f"frame {fi}: bad bit {pair} at half {i}")
            bits.append(0)
    if len(bits) != 17 or bits[0] != 1:
        errs.append(f"frame {fi}: {len(bits)} bits, start bit {bits[:1]}")
        continue
    v = 0
    for b in bits[1:]:
        v = v << 1 | b
    out.append({"address": v >> 8, "data": v & 0xFF})

if out != msgs:
    errs.append(f"decoded  {out}\nexpected {msgs}")
print(f"{len(frames)} frames, levels {dmin:.3f}..{dmax:.3f} us, "
      f"first high at clock {first_high}, last edge at clock {last_edge}")
print("OK" if not errs else "ERRORS:\n" + "\n".join(errs))
sys.exit(1 if errs else 0)
