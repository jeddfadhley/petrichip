"""Independent decoder for the EV1527 waveform on pin 8 (uo_out[0]), written
from TASK.md. Usage: python3 check_trace.py TRACE.txt MSGS.json [TOTAL_CLOCKS]"""
import json
import sys

CLK = 20e-9
T = 350e-6


def sec(n):
    return n * CLK


def main(trace, msgs_path, total=None):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = [(int(a), int(b, 16)) for a, b in (ln.split() for ln in open(trace))]
    end = int(total) if total else ch[-1][0]
    lv, edges = None, []
    for n, v in ch:
        if (v >> 9) & 0x3F:
            print("FAIL: another output pin (9-14) high at", n)
            return 1
        d = v >> 8 & 1
        if lv is None:
            if d:
                print("FAIL: DOUT high at start")
                return 1
        elif d != lv:
            edges.append((n, d))
        lv = d
    if lv != 0:
        print("FAIL: DOUT high at end")
        return 1
    rises = [n for n, d in edges if d == 1]
    falls = [n for n, d in edges if d == 0]
    assert len(rises) == len(falls)

    def ok1(x):
        return 0.9 * T <= sec(x) <= 1.1 * T

    def ok3(x):
        return 2.7 * T <= sec(x) <= 3.3 * T

    words, cur, bad = [], [], 0
    for i, (r, f) in enumerate(zip(rises, falls)):
        hi = f - r
        lo = (rises[i + 1] if i + 1 < len(rises) else end) - f
        if len(cur) < 24:
            if ok1(hi) and ok3(lo):
                cur.append(0)
            elif ok3(hi) and ok1(lo):
                cur.append(1)
            else:
                print(f"FAIL bit {len(cur)} of word {len(words)}: hi {hi} lo {lo} clocks")
                bad += 1
                cur.append(None)
        else:
            if not (ok1(hi) and sec(lo) >= 31 * T * 0.9):
                print(f"FAIL sync of word {len(words)}: hi {hi} lo {lo} clocks")
                bad += 1
            words.append((cur, hi, lo))
            cur = []
    if cur:
        print("FAIL: trailing partial word", len(cur))
        bad += 1
    if len(words) != len(msgs):
        print("FAIL: words", len(words), "msgs", len(msgs))
        bad += 1
    for k, (m, (bits, hi, lo)) in enumerate(zip(msgs, words)):
        exp = [(m["code"] >> i) & 1 for i in range(20)] + [(m["data"] >> i) & 1 for i in range(4)]
        if bits != exp:
            print("FAIL word", k, bits, exp)
            bad += 1
    widths = {}
    for i, (r, f) in enumerate(zip(rises, falls)):
        lo = (rises[i + 1] if i + 1 < len(rises) else end) - f
        widths.setdefault("hi", set()).add(f - r)
        widths.setdefault("lo", set()).add(lo)
    print(f"{len(words)} words; high widths {sorted(widths.get('hi', []))}; "
          f"low widths {sorted(widths.get('lo', []))} (clocks)")
    print(f"first rise at clock {rises[0] if rises else None}, last fall {falls[-1] if falls else None}, trace end {end}")
    print("PASS" if not bad else f"{bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
