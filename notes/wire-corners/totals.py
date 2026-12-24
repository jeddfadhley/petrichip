#!/usr/bin/env python3
"""Total wire R and C in each SPEF, and their ratio to the first one."""
import sys

ref = None
for p in sys.argv[1:]:
    sec, r, c = "", 0.0, 0.0
    for ln in open(p):
        if ln.startswith("*RES"):
            sec = "R"
        elif ln.startswith("*D_NET"):
            sec, c = "", c + float(ln.split()[2])
        elif ln.startswith(("*CAP", "*CONN", "*END")):
            sec = ""
        elif sec == "R" and ln.strip():
            r += float(ln.split()[3])
    ref = ref or (r, c)
    print(f"{p.split('/')[-1]:14s} R {r / 1e6:8.3f} Mohm (x{r / ref[0]:.3f})   C {c:8.2f} pF (x{c / ref[1]:.4f})")
