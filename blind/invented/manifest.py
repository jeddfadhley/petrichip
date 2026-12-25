#!/usr/bin/env python3
"""blind/manifest.py for this folder: every git-tracked file of blind/invented.

    python3 blind/invented/manifest.py > blind/invented/MANIFEST.sha256
    python3 blind/invented/manifest.py --check

Links are left out: they lead to first-part files, which blind/MANIFEST.sha256 covers.
"""
import hashlib
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
ME = "blind/invented/MANIFEST.sha256"


def sha(n):
    return hashlib.sha256(open(os.path.join(ROOT, n), "rb").read()).hexdigest()


if "--check" in sys.argv:
    want = [ln.rstrip("\n").split("  ", 1) for ln in open(os.path.join(ROOT, ME))]
    bad = [n for h, n in want if not os.path.exists(os.path.join(ROOT, n)) or sha(n) != h]
    print("".join(f"changed: {n}\n" for n in bad) + f"{len(want)} files, {len(bad)} changed")
    sys.exit(bool(bad))
names = subprocess.run(["git", "-C", ROOT, "ls-files", "blind/invented"], capture_output=True, text=True, check=True)
for n in sorted(filter(None, names.stdout.split("\n"))):
    if n != ME and not os.path.islink(os.path.join(ROOT, n)):
        print(f"{sha(n)}  {n}")
