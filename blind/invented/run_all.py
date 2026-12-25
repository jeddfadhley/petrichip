#!/usr/bin/env python3
"""blind/run_all.py for the drawn protocols (blind/invented/pool.txt).

    PRESET=feat-safe python3 blind/invented/run_all.py <run-dir> <model>
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("shared_run_all", os.path.join(HERE, "..", "run_all.py"))
A = importlib.util.module_from_spec(_s)
_s.loader.exec_module(A)
A.HERE = HERE                           # its pool.txt and run_round.sh are the ones here

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    for f in ("pool.txt", "FROZEN.txt"):
        if not os.path.exists(os.path.join(HERE, f)):
            sys.exit(f"the round is not open: no blind/invented/{f}")
    A.main(*sys.argv[1:])
