#!/usr/bin/env python3
"""How much does wire capacitance really move between the typ and max/min ITF?

  python3 field.py PDK_DIR

2D finite-difference solve of the ITF stack: one wire at minimum width, alone or
between two grounded neighbours, over a grounded substrate. Only the RATIO to typ is
used; it tells how tight the bound in decks.py is. Not an extraction deck.
"""
import re
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

pdk = Path(sys.argv[1])
H = float(sys.argv[2]) if len(sys.argv) > 2 else 0.03  # grid, um


def stack(name):
    """Bottom-up dielectric slabs [(z0, z1, er)], conductor bottoms {name: (z, t, w, s)}."""
    rows = re.findall(r"^(DIELECTRIC|CONDUCTOR)\s+(\w+)\s*\{(.*?)\}", (pdk / f"libs.tech/parasitics/itf/sg13cmos5l_{name}.itf").read_text(), re.M)
    z, slabs, cond = 0.0, [], {}
    for kind, n, body in reversed(rows):
        v = {k: float(x) for k, x in re.findall(r"(\w+)=([\d.]+)", body)}
        if kind == "CONDUCTOR":
            cond[n] = (z, v["THICKNESS"], v["WMIN"], v["SMIN"])
        else:
            slabs.append((z, z + v["THICKNESS"], v["ER"]))
            z += v["THICKNESS"]
    return slabs, cond, z


def cap(name, layer, spacing):
    slabs, cond, top = stack(name)
    z0, t, w, s = cond[layer]
    half, nx, nz = 5.0, int(10.0 / H), int(min(top, 9.0) / H)
    x, z = (np.arange(nx) + 0.5) * H - half, (np.arange(nz) + 0.5) * H
    er = np.ones(nz)
    for a, b, e in slabs:
        er[(z >= a) & (z < b)] = e
    eps = np.repeat(er[:, None], nx, 1)
    fix = np.full((nz, nx), np.nan)
    rz = (z >= z0) & (z < z0 + t)
    fix[np.ix_(rz, np.abs(x) < w / 2)] = 1.0
    if spacing:
        d = spacing * s + w
        fix[np.ix_(rz, np.abs(np.abs(x) - d) < w / 2)] = 0.0
    idx = np.arange(nx * nz).reshape(nz, nx)
    I, J, V = [], [], []
    for a, b, ea, eb in ((idx[:, :-1], idx[:, 1:], eps[:, :-1], eps[:, 1:]), (idx[:-1], idx[1:], eps[:-1], eps[1:])):
        g = (2 * ea * eb / (ea + eb)).ravel()
        a, b = a.ravel(), b.ravel()
        I += [a, b, a, b]; J += [b, a, a, b]; V += [-g, -g, g, g]
    I.append(idx[0]); J.append(idx[0]); V.append(2 * eps[0])  # substrate at 0 V
    A = coo_matrix((np.concatenate(V), (np.concatenate(I), np.concatenate(J)))).tocsr()
    f = fix.ravel()
    free, known = np.isnan(f), ~np.isnan(f)
    u = np.where(known, f, 0.0)
    u[free] = spsolve(A[free][:, free], -(A[free][:, known] @ f[known]))
    return float(u @ (A @ u)) * 8.854e-3  # fF/um


print("wire       neighbours      typ C fF/um   min/typ   max/typ")
for layer in ("Metal1", "Metal2", "Metal3", "Metal4"):
    for sp, text in ((1, "min spacing"), (3, "3x spacing"), (0, "none")):
        c = {n: cap(n, layer, sp) for n in ("min", "typ", "max")}
        print(f"{layer:10s} {text:14s} {c['typ']:9.4f}   {c['min'] / c['typ']:9.4f} {c['max'] / c['typ']:9.4f}")
