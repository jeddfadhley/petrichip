#!/usr/bin/env python3
"""Table and fit from sizing/runs/*.stat (yosys stat -liberty, IHP cmos5l typ).

Usage: python3 sizing/summarize.py
Model: area = A_LAT*cfg_bits + a*P*R + b*R + c*T + d   (latch config, LATCH=1)
       flop config adds (49.0 + 18.1 - 30.8) um2 per config bit (dfrbpq + mux2 - dlhq).
"""
import glob, math, os, re

CORE_UM2 = 1718.4 * 703.08   # 8x4 die 1724.16 x 710.64, minus TT margins (6 sites L/R, 1 row T/B)
A_LAT = 30.8448              # sg13cmos5l_dlhq_1


def clog2(v):
    n = max(1, math.ceil(math.log2(v))) if v > 1 else 1
    return n


def cfg_bits(P, R, T, C, K):
    nb0 = 2 * P + 2 * (clog2(P) + 2) + 14 + 2 * (clog2(C) + 2) + 2 * (clog2(K) + 2) + 14
    return T * (nb0 + 16) + (R - T) * nb0


def parse(path):
    m = re.search(r"p(\d+)_r(\d+)_t(\d+)_c(\d+)_k(\d+)_d(\d+)_l(\d)(?:_a(\d))?\.stat$", path)
    P, R, T, C, K, D, L = map(int, m.groups()[:7])
    A = int(m.group(8) or 0)
    txt = open(path).read()
    area = float(re.search(r"Chip area for module .*?: ([\d.]+)", txt).group(1))
    ff = sum(int(n) for n, c in re.findall(r"^\s+(\d+)\s+\S+\s+sg13cmos5l_(dfrbpq?|sdf\w+)_\d", txt, re.M))
    lat = sum(int(n) for n, c in re.findall(r"^\s+(\d+)\s+\S+\s+sg13cmos5l_(dl[hl]\w*)_\d", txt, re.M))
    cells = int(re.search(r"^\s+(\d+)\s+\S+\s+cells$", txt, re.M).group(1))
    return dict(P=P, R=R, T=T, C=C, K=K, D=D, L=L, A=A, area=area, ff=ff, lat=lat, cells=cells,
                cfg=cfg_bits(P, R, T, C, K))


def solve(rows, cols):
    # least squares via normal equations (tiny)
    n = len(cols[0])
    ata = [[sum(c[i] * c[j] for c in cols) for j in range(n)] for i in range(n)]
    atb = [sum(c[i] * y for c, y in zip(cols, rows)) for i in range(n)]
    for i in range(n):  # gaussian elimination
        p = max(range(i, n), key=lambda r: abs(ata[r][i]))
        ata[i], ata[p] = ata[p], ata[i]; atb[i], atb[p] = atb[p], atb[i]
        for r in range(n):
            if r != i:
                f = ata[r][i] / ata[i][i]
                ata[r] = [a - f * b for a, b in zip(ata[r], ata[i])]
                atb[r] -= f * atb[i]
    return [atb[i] / ata[i][i] for i in range(n)]


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    rs = sorted((parse(p) for p in glob.glob(os.path.join(here, "runs", "p*.stat"))),
                key=lambda r: (r["L"], r["A"], r["area"]))
    print("| P | R | T | C | K | cfg | store | PA_OR | cells | flops | latches | area um2 | % core |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rs:
        print(f"| {r['P']} | {r['R']} | {r['T']} | {r['C']} | {r['K']} | {r['cfg']:,} | "
              f"{'latch' if r['L'] else 'flop'} | {r['A']} | {r['cells']:,} | {r['ff']:,} | {r['lat']:,} | "
              f"{r['area']:,.0f} | {100 * r['area'] / CORE_UM2:.1f} |")
    for f in sorted(glob.glob(os.path.join(here, "runs", "rtl_*.stat"))):
        txt = open(f).read()
        area = float(re.search(r"Chip area for module .*?: ([\d.]+)", txt).group(1))
        ff = sum(int(n) for n in re.findall(r"^\s+(\d+)\s+\S+\s+sg13cmos5l_dfrbpq?_\d", txt, re.M))
        print(f"real RTL {os.path.basename(f)[4:-5]}: {area:,.0f} um2 ({100 * area / CORE_UM2:.1f}% core), {ff:,} flops")
    fit = [r for r in rs if r["L"] == 1 and r["A"] == 1]
    if len(fit) >= 4:
        y = [r["area"] - A_LAT * r["cfg"] for r in fit]
        cols = [[r["P"] * r["R"], r["R"], r["T"], 1.0] for r in fit]
        a, b, c, d = solve(y, cols)
        print(f"\nfit (latch config, lean pins): area = {A_LAT}*cfg + {a:.1f}*P*R + {b:,.0f}*R + {c:,.0f}*T + {d:,.0f}")
        for r in fit:
            pred = A_LAT * r["cfg"] + a * r["P"] * r["R"] + b * r["R"] + c * r["T"] + d
            print(f"  P{r['P']} R{r['R']} T{r['T']}: measured {r['area']:,.0f} model {pred:,.0f} "
                  f"({100 * (pred / r['area'] - 1):+.1f}%)")
        print("\npredictions (C4 K2; flop config = +36.3 um2 per cfg bit):")
        for P, R, T in [(32, 48, 32), (32, 48, 24), (32, 40, 32), (32, 40, 24), (32, 36, 24), (32, 32, 24),
                        (24, 40, 24), (48, 48, 32), (48, 64, 32), (64, 64, 48), (64, 96, 64)]:
            cb = cfg_bits(P, R, T, 4, 2)
            pred = A_LAT * cb + a * P * R + b * R + c * T + d
            print(f"  P{P} R{R} T{T}: cfg {cb:,}  latch {pred:,.0f} ({100 * pred / CORE_UM2:.0f}%)  "
                  f"flop {pred + 36.3 * cb:,.0f} ({100 * (pred + 36.3 * cb) / CORE_UM2:.0f}%)")

if __name__ == "__main__":
    main()
