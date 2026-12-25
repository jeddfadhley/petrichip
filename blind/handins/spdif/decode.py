"""Independent S/PDIF checker for a pin trace, written from TASK.md.

    python3 handin/spdif/decode.py TRACE.txt MSGS.json

TRACE.txt is run_handin.py --trace output ("<clock> <hex>" per change).
Checks: idle before the stream, pulse lengths, biphase mark, preambles
(Z on frame 0 of each 192-frame block, X, Y), audio LSB first, V, U = 0,
channel status (bits 2 25 32 33 35), even parity, the end transition,
the average UI (+-1000 ppm) and the jitter (0.91 clock from a least-squares
UI grid in every 8192-UI window).
"""
import json
import sys

UI = 3125 / 384
CS_ONES = {2, 25, 32, 33, 35}
PRE = {"Z": "11101000", "X": "11100010", "Y": "11100100"}


def edges_from_trace(path, bit=8):
    out, last = [], None
    for line in open(path):
        n, v = line.split()
        lv = int(v, 16) >> bit & 1
        if lv != last:
            out.append((int(n), lv))
            last = lv
    return out


def check(edges, msgs, total_clocks=None, quiet=False):
    errs = []
    if len(edges) < 3:
        return ["no stream"]
    lv0 = edges[0][1]
    ts = [t for t, _ in edges[1:]]          # transitions (edges[0] is the start level)
    t0 = ts[0]
    # idle before
    if edges[0][0] != 0:
        errs.append("trace does not start at clock 0")
    if t0 - edges[0][0] < 1042:
        errs.append(f"idle before stream only {t0 - edges[0][0]} clocks")
    # pulse lengths in UI
    k = [0]
    for a, b in zip(ts, ts[1:]):
        u = (b - a) / UI
        r = round(u)
        if r not in (1, 2, 3) or abs(u - r) > 0.3:
            errs.append(f"bad pulse {b - a} clocks at {a}")
            break
        k.append(k[-1] + r)
    nui = k[-1]
    # levels per UI
    lev = []
    cur = 1 - lv0
    for i in range(len(k) - 1):
        lev += [cur] * (k[i + 1] - k[i])
        cur ^= 1
    lev.append(cur)                         # UI after the last transition
    # expected subframes
    frames = [(m["validity"], f) for m in msgs for f in m["frames"]]
    want_ui = 128 * len(frames) + 1         # + the closing transition's UI
    if nui + 1 != want_ui:
        errs.append(f"stream has {nui + 1} UI starts, want {want_ui}")
    pos = 0
    nfr = 0
    for fi, (v, (l, r)) in enumerate(frames):
        for sf, word in ((0, l), (1, r)):
            seg = lev[pos:pos + 64]
            if len(seg) < 64:
                errs.append(f"stream ends inside frame {fi}")
                return errs
            base = seg[0] ^ 1               # level before the preamble
            pre = "".join(str(x ^ base) for x in seg[:8])
            want = "Y" if sf else ("Z" if fi % 192 == 0 else "X")
            if pre != PRE[want]:
                errs.append(f"frame {fi} sf {sf}: preamble {pre}, want {want}")
            prev = seg[7]
            bits = []
            for s in range(4, 32):
                a, b = seg[2 * s], seg[2 * s + 1]
                if a == prev:
                    errs.append(f"frame {fi} sf {sf} slot {s}: no transition at start")
                bits.append(int(a != b))
                prev = b
            wv = sum(b << i for i, b in enumerate(bits[:24]))
            if wv != word:
                errs.append(f"frame {fi} sf {sf}: audio {wv:06x} want {word:06x}")
            if bits[24] != v:
                errs.append(f"frame {fi} sf {sf}: V {bits[24]} want {v}")
            if bits[25] != 0:
                errs.append(f"frame {fi} sf {sf}: U {bits[25]}")
            c = int(fi % 192 in CS_ONES)
            if bits[26] != c:
                errs.append(f"frame {fi} sf {sf}: C {bits[26]} want {c}")
            if sum(bits) % 2:
                errs.append(f"frame {fi} sf {sf}: odd parity")
            pos += 64
            if len(errs) > 20:
                return errs
        nfr += 1
    # end: one transition 1 or 2 UI after the previous, then steady
    if pos != nui:
        errs.append(f"closing transition at UI {nui}, want {pos}")
    # rate and jitter on transition times vs UI index
    n = len(ts)
    meanui = (ts[-1] - ts[0]) / k[-1]
    ppm = (meanui / UI - 1) * 1e6
    if abs(ppm) > 1000:
        errs.append(f"rate {ppm:.0f} ppm")
    worst = 0.0
    W = 8192
    i0 = 0
    step = 2048
    start_ui = 0
    while True:
        lo, hi = start_ui, start_ui + W
        idx = [j for j in range(i0, n) if lo <= k[j] <= hi] if False else None
        # indices of transitions with k in [lo, hi]
        js = []
        j = i0
        while j < n and k[j] < lo:
            j += 1
        i0 = j
        while j < n and k[j] <= hi:
            js.append(j)
            j += 1
        if len(js) < 2:
            break
        xs = [k[j] for j in js]
        ys = [ts[j] for j in js]
        mx = sum(xs) / len(xs)
        my = sum(ys) / len(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        sl = sxy / sxx
        # minimax would be tighter; least squares is a conservative stand-in
        dev = max(abs(y - (my + sl * (x - mx))) for x, y in zip(xs, ys))
        worst = max(worst, dev)
        if hi >= k[-1]:
            break
        start_ui += step
    if worst > 0.91:
        errs.append(f"jitter {worst:.3f} clocks")
    if total_clocks is not None and total_clocks - ts[-1] < 100:
        errs.append("trace ends right after the stream")
    if not quiet:
        print(f"{len(frames)} frames, {n} transitions, first at {t0}, last at {ts[-1]}, "
              f"mean UI {meanui:.5f} ({ppm:+.0f} ppm), worst jitter {worst:.3f} clk")
    return errs


if __name__ == "__main__":
    e = edges_from_trace(sys.argv[1])
    msgs = [it["msg"] if "msg" in it else it for it in json.load(open(sys.argv[2]))]
    errs = check(e, msgs)
    print("OK" if not errs else "\n".join(errs[:30]))
    sys.exit(1 if errs else 0)
