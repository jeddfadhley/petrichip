"""Independent-ish checker for an XY2-100 trace from kit/run_handin.py --trace.
Usage: python3 check_trace.py TRACE MSGS.json
Checks every rule in TASK.md on the 20 ns grid and decodes the frames."""
import json
import sys

CLK, SYNC, DATA = 8, 9, 10


def main(trace, msgs_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split())) for l in open(trace)]
    end = ch[-1][0] + 1
    # expand to per-clock levels lazily: list of (t, v)
    def lv(v, p): return v >> p & 1
    errs = []
    # find first rising edge of CLOCK
    edges = []          # (t, 'r'|'f')
    prev = None
    for t, v in ch:
        c = lv(v, CLK)
        if prev is not None and c != prev:
            edges.append((t, "r" if c else "f"))
        prev = c
    if not edges or edges[0][1] != "r":
        # first edge must be a rise (or clock starts high: pins may leave reset high)
        if edges and edges[0][1] == "f":
            errs.append("first CLOCK edge is a fall")
    t0 = edges[0][0]
    if lv(ch[-1][1], CLK) != 1:
        errs.append("CLOCK not high at end")

    def at(t):          # pin value during clock t
        lo, hi = 0, len(ch) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if ch[mid][0] <= t:
                lo = mid
            else:
                hi = mid - 1
        return ch[lo][1]

    # DATA/SYNC changes while CLOCK low (judged from the first rise on)
    for t, v in ch:
        if t <= t0:
            continue
        pv = at(t - 1)
        if (pv ^ v) >> SYNC & 3 and not lv(v, CLK):
            errs.append(f"DATA/SYNC change at {t} while CLOCK low")
    falls = [t for t, k in edges if k == "f"]
    rises = [t for t, k in edges if k == "r"]
    if len(falls) != 20 * len(msgs):
        errs.append(f"{len(falls)} falls, expected {20 * len(msgs)}")
    frames = [falls[i:i + 20] for i in range(0, len(falls), 20)]
    for fi, fr in enumerate(frames):
        bits, syncs = [], []
        for k, tf in enumerate(fr):
            v = at(tf - 1)                      # latched level just before the fall
            bits.append(lv(v, DATA))
            syncs.append(lv(v, SYNC))
            # stable >= 100 ns (5 samples, minus 1 tolerance)
            last_change = max([t for t, w in ch if t < tf and (at(t - 1) ^ w) >> SYNC & 3] or [-10**9])
            if tf - last_change < 4:
                errs.append(f"frame {fi} bit {k+1}: DATA/SYNC stable only {tf - last_change} clocks")
            # the rise before this fall, and the next rise
            rb = max(r for r in rises if r < tf)
            ra = min([r for r in rises if r > tf] or [None] if True else [None]) if any(r > tf for r in rises) else None
            hi_ = tf - rb
            if k == 0:
                if hi_ < 10 - 1:
                    errs.append(f"frame {fi} bit 1 high {hi_}")
            elif not 10 - 1 <= hi_ <= 15 + 1:
                errs.append(f"frame {fi} bit {k+1} high {hi_}")
            if ra is None:
                errs.append(f"frame {fi} bit {k+1}: no ending rise")
                continue
            lo_ = ra - tf
            if not 10 - 1 <= lo_ <= 15 + 1:
                errs.append(f"frame {fi} bit {k+1} low {lo_}")
            if k:
                if not 24 <= tf - fr[k - 1] <= 26:      # 490-510 ns +- 1 sample
                    errs.append(f"frame {fi} bit {k+1} fall period {tf - fr[k-1]}")
                if not 24 <= ra - rb <= 26:
                    errs.append(f"frame {fi} bit {k+1} rise period {ra - rb}")
        exp_sync = [1] * 19 + [0]
        if syncs != exp_sync:
            errs.append(f"frame {fi} SYNC {syncs}")
        if bits[:3] != [0, 0, 1]:
            errs.append(f"frame {fi} control {bits[:3]}")
        if sum(bits) % 2:
            errs.append(f"frame {fi} parity odd")
        word = int("".join(map(str, bits[3:19])), 2)
        if fi < len(msgs) and word != msgs[fi]:
            errs.append(f"frame {fi} word {word:#06x} != {msgs[fi]:#06x}")
    # back-to-back stats
    gaps = [frames[i + 1][0] - frames[i][-1] for i in range(len(frames) - 1)]
    print(f"{len(frames)} frames decoded, first rise at {t0}, frame gaps (fall to fall) "
          f"min {min(gaps) if gaps else '-'} max {max(gaps) if gaps else '-'}")
    print("OK" if not errs else "ERRORS:\n  " + "\n  ".join(errs[:30]))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
