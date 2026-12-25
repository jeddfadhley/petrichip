#!/usr/bin/env python3
"""Hashes of everything the blind round rests on.

    python3 blind/manifest.py > blind/MANIFEST.sha256     before the seal
    python3 blind/manifest.py --check                     any time after it

The tools, harness, sheets, hidden tests and manual; not what the round adds.
"""
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, "blind", "MANIFEST.sha256")


def lines():
    names = subprocess.run(["git", "-C", ROOT, "ls-files", "blind", "sw/petri", "src/petrichip_core.v", "drafts/manual.md"],
                           capture_output=True, text=True, check=True).stdout.split("\n")
    for n in sorted(filter(None, names)):
        if n != "blind/MANIFEST.sha256":
            yield f"{hashlib.sha256(open(os.path.join(ROOT, n), 'rb').read()).hexdigest()}  {n}"


if "--check" in sys.argv:
    bad = 0
    want = [ln.rstrip("\n").split("  ", 1) for ln in open(FILE)]
    for h, n in want:
        p = os.path.join(ROOT, n)
        if not os.path.exists(p) or hashlib.sha256(open(p, "rb").read()).hexdigest() != h:
            bad += 1
            print("changed:", n)
    print(f"{len(want)} files, {bad} changed")
    sys.exit(bad > 0)
print("\n".join(lines()))
