#!/usr/bin/env python3
"""The draw: 10 of the candidates, from one public random value.

    python3 blind/invented/draw.py show <64 hex digits>    print what a value would pick
    python3 blind/invented/draw.py test                    checks on made-up values
    python3 blind/invented/draw.py draw                    the real one, once

The rule. B is the beacon's randomness, 64 lowercase hex digits. Sort the
candidates (candidates.txt) by sha256("B:petri-invented:<id>"), read as hex.
The first 10 are drawn, and run in that order. Nothing else enters the choice.

`draw` reads draw-beacon.txt, whose first word is B. It refuses if a candidate's
files are missing or are not the ones sealed on 15 Dec 2026, or if pool.txt
exists. It writes pool.txt, which the harness reads as the round's protocols.
"""
import collections
import hashlib
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("inv_hidden", os.path.join(HERE, "hidden.py"))
HID = importlib.util.module_from_spec(_s)
_s.loader.exec_module(HID)
N = 10


def pick(beacon, ids):
    if not re.fullmatch(r"[0-9a-f]{64}", beacon):
        raise ValueError("the beacon value must be 64 lowercase hex digits")
    if len(set(ids)) != len(ids) or len(ids) < N:
        raise ValueError("the candidates must be distinct, and at least 10")
    return sorted(ids, key=lambda p: hashlib.sha256(f"{beacon}:petri-invented:{p}".encode()).hexdigest())[:N]


def test():
    ids = HID.candidates()
    fake = [hashlib.sha256(f"made-up {i}".encode()).hexdigest() for i in range(20000)]
    count = collections.Counter()
    for b in fake:
        d = pick(b, ids)
        assert len(set(d)) == N and set(d) <= set(ids)
        count.update(d)
    for b in fake[:200]:
        assert pick(b, ids) == pick(b, ids[::-1]) == pick(b, sorted(ids))   # the file's order is irrelevant
        left = [p for p in ids if p != pick(b, ids)[-1]]
        assert pick(b, left)[:N - 1] == pick(b, ids)[:N - 1]    # removing one moves only the rest up
    for bad in ("", "abc", fake[0].upper(), fake[0] + "0"):
        try:
            pick(bad, ids)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad!r}")
    want = len(fake) * N / len(ids)
    sd = (want * (1 - N / len(ids))) ** .5
    worst = max(abs(c - want) for c in count.values()) / sd
    assert len(count) == len(ids) and worst < 4.5
    print(f"{len(ids)} candidates, {len(fake)} made-up values: always 10 distinct; each id drawn "
          f"{min(count.values())} to {max(count.values())} times, {want:.0f} expected (worst {worst:.1f} sd)")
    print(f"example, sha256('made-up 0') = {fake[0]}:\n  {' '.join(pick(fake[0], ids))}")


def draw():
    src, out = os.path.join(HERE, "draw-beacon.txt"), os.path.join(HERE, "pool.txt")
    if os.path.exists(out):
        sys.exit("pool.txt exists: the draw is done, once")
    if not os.path.exists(src):
        sys.exit("no draw-beacon.txt: the beacon round is not fixed or not out yet")
    ids = HID.candidates()
    bad = [x for p in ids for x in HID.unsealed(p)]
    if bad:
        sys.exit("candidates without their sealed files: " + ", ".join(bad))
    b = open(src).read().split()[0]
    got = pick(b, ids)
    with open(out, "w") as f:
        f.write(f"# drawn by draw.py from {len(ids)} candidates, beacon {b}\n" + "\n".join(got) + "\n")
    print("\n".join(got))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["show"] and len(a) == 2:
        print("\n".join(pick(a[1], HID.candidates())))
    elif a == ["test"]:
        test()
    elif a == ["draw"]:
        draw()
    else:
        sys.exit(__doc__)
