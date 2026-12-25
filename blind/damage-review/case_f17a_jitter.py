"""SEESAW sender model (SPEC 'Timing tolerance'): one unit u per cell (LOW = a*u, HIGH = b*u),
every edge may be off its ideal place by at most J samples. Smallest J for which a recording
is consistent with that model, by exact interval propagation along each message."""
import os, random
import lib
C2 = os.path.join(lib.HERE, "code2")
C = lib.load_mod(os.path.join(C2, "kit", "invcommon.py"), "invcommon")
ref = lib.load_mod(os.path.join(C2, "f17a", "ref.py"), "inv_ref_f17a")
r = lib.result("f17a", base=lib.P2)
start = r["capture_start"]
s = lib.expand(lib.load_runs(lib.trace_path("f17a", base=lib.P2)))
fl = {n: d for n, w, d in lib.controls.faults(s, [0])}

def cells(t):
    w = [x & 1 for x in t[start:]]
    rs = ref._runs(w)
    out, pos, i = [], rs[0][1], 1
    while i < len(rs):
        hdr = rs[i][1]; st = pos; pos += hdr; i += 1
        cl = []
        while i < len(rs):
            L = rs[i][1]
            if L >= 1000:
                pos += L; i += 1; break
            H = rs[i + 1][1]
            cl.append((L, H, ref.classify(L, H)))
            pos += L + H; i += 2
        out.append((st + start, hdr, cl))
    return out

def feasible(cl, J):
    lo, hi = -J, J                      # jitter of the falling edge that starts cell 0 (header's unit is free)
    for L, H, v in cl:
        a, b = ref.CELL[v]
        D = b * L - a * H
        # mid-edge jitter m = (D + b*j_in + a*j_out) / (a + b), |m| <= J, |j_out| <= J
        # also u = (L - m + j_in)/a in [50, 200]: far from binding here, checked at the end
        nlo = (-J * (a + b) - D - b * hi) / a
        nhi = (J * (a + b) - D - b * lo) / a
        nlo, nhi = max(nlo, -J), min(nhi, J)
        if nlo > nhi + 1e-12:
            return False
        lo, hi = nlo, nhi
    return True

def jmin(cl):
    a, b = 0.0, 200.0
    for _ in range(60):
        m = (a + b) / 2
        if feasible(cl, m):
            b = m
        else:
            a = m
    return b

for name, t in (("clean", s), ("shift-damaged", fl["shift"])):
    cc = cells(t)
    js = [jmin(cl) for _, _, cl in cc]
    worst = max(range(len(js)), key=lambda k: js[k])
    print(f"{name}: smallest per-edge displacement J that fits 'one unit per cell', per message (samples): {[round(j, 2) for j in js]}; worst {js[worst]:.2f} samples = {js[worst] * 20:.0f} ns in message #{worst}")
    allc = [c for _, _, cl in cc for c in cl]
    single = max(abs(ref.CELL[v][1] * L - ref.CELL[v][0] * H) / (2 * (ref.CELL[v][0] + ref.CELL[v][1])) for L, H, v in allc)
    print(f"   lower bound from the worst single cell alone: {single:.3f} samples")
    us = [L / ref.CELL[v][0] for L, H, v in allc] + [H / ref.CELL[v][1] for L, H, v in allc]
    print(f"   units implied by single runs: {min(us):.2f}..{max(us):.2f} samples (spec: 50..200); headers {sorted({h for _, h, _ in cc})} samples")
print("spec sender tolerance: each edge up to 2 samples (40 ns) plus sampling rounding; ratio windows x/÷ 1.25")
