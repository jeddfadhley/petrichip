"""Checker for an em4100 trace, written from TASK.md (not used by handin.py).

    python3 handin/em4100/check_trace.py MSGS.json TRACE.txt

Builds each message's 64-bit frame, then walks the pin-8 transitions of the
trace: one rise, >= 1 bit idle high, then per frame exactly the Manchester
transitions at their grid places (+-200 clocks from that frame's first
transition), gaps high, one final fall, nothing after.
"""
import json
import sys

BIT, HALF, TOL = 25600, 12800, 200


def frame_bits(c, d):
    v = c << 32 | d
    nib = [(v >> (36 - 4 * i)) & 0xF for i in range(10)]
    bits = [1] * 9
    for x in nib:
        b = [(x >> (3 - j)) & 1 for j in range(4)]
        bits += b + [sum(b) & 1]
    for j in range(4):
        bits.append(sum((x >> (3 - j)) & 1 for x in nib) & 1)
    bits.append(0)
    assert len(bits) == 64
    return bits


def decode_frame(trs, i, t0):
    """Manchester-decode 64 bits from transitions trs[i:] with first mid at t0.
    Returns (bits, next index, errors)."""
    errs, bits = [], []
    level = 1                       # line high before the header
    for k in range(64):
        start, mid = t0 - HALF + k * BIT, t0 + k * BIT
        # optional transition at the cell start
        if i < len(trs) and abs(trs[i][0] - start) <= TOL and k > 0:
            level = trs[i][1]
            i += 1
        if i >= len(trs) or abs(trs[i][0] - mid) > TOL:
            errs.append(f"bit {k}: no transition at mid {mid} (next {trs[i] if i < len(trs) else None})")
            return bits, i, errs
        first = level
        level = trs[i][1]
        if level == first:
            errs.append(f"bit {k}: bad level")
        bits.append(first)
        i += 1
    return bits, i, errs


def main():
    items = json.load(open(sys.argv[1]))
    msgs = [it["msg"] for it in items]
    trs, prev = [], None
    for line in open(sys.argv[2]):
        t, v = line.split()
        lv = int(v, 16) >> 8 & 1
        if prev is not None and lv != prev:
            trs.append((int(t), lv))
        prev = lv
    first_level = int(open(sys.argv[2]).readline().split()[1], 16) >> 8 & 1
    ok = True
    i = 0
    if first_level == 0:
        assert trs[0][1] == 1, "first change is not a rise"
        rise = trs[0][0]
        i = 1
    else:
        rise = 0
    for n, m in enumerate(msgs):
        if i >= len(trs):
            print(f"frame {n}: missing"); ok = False; break
        t0 = trs[i][0]
        if trs[i][1] != 0:
            print(f"frame {n}: first transition is not a fall"); ok = False; break
        cell0 = t0 - HALF
        if n == 0:
            idle = cell0 - rise
            print(f"idle high before first frame: {idle} clocks")
            if idle < BIT - TOL:
                print("  too short"); ok = False
        else:
            print(f"frame {n}: gap {cell0 - last_end} clocks")
            if cell0 - last_end < -TOL:
                print("  overlap"); ok = False
        bits, i, errs = decode_frame(trs, i, t0)
        want = frame_bits(m["customer"], m["id"])
        if errs or bits != want:
            ok = False
            print(f"frame {n}: FAIL {errs} got {bits} want {want}")
        else:
            print(f"frame {n}: OK {m}")
        last_end = t0 - HALF + 64 * BIT
    rest = trs[i:]
    if len(rest) != 1 or rest[0][1] != 0:
        print("after last frame: expected exactly one fall, got", rest[:5]); ok = False
    else:
        print(f"final fall {rest[0][0] - last_end} clocks after the last stop bit cell")
    print("CHECK", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
