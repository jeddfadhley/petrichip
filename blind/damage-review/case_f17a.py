import os, random
import lib
C2 = os.path.join(lib.HERE, "code2")
C = lib.load_mod(os.path.join(C2, "kit", "invcommon.py"), "invcommon")
ref = lib.load_mod(os.path.join(C2, "f17a", "ref.py"), "inv_ref_f17a")
dec2 = lib.load_mod(os.path.join(C2, "f17a", "dec2.py"), "inv_dec2_f17a")
r = lib.result("f17a", base=lib.P2)
msgs = C.canon(ref.messages(random.Random(r["seed"])))
start = r["capture_start"]
runs = lib.load_runs(lib.trace_path("f17a", base=lib.P2)); s = lib.expand(runs)
CH = {w: k for k, w in enumerate(ref.WIRES)}
print("samples", len(s), "json clocks", r["clocks"], "capture_start", start, "channels", CH, "messages", len(msgs))
def verdict(t):
    wire = C.tx_wires(t, len(ref.WIRES), start)
    ok, res = C.judge_wire({"ref": ref, "dec2": dec2}, wire, msgs)
    return ok, res
ok, res = verdict(s)
print("clean: ok", ok, {k: (m == msgs, p[:2]) for k, (m, p) in res.items()})
sealed = {n: (v, w) for n, v, w in r["wire_faults"]}
fl = {}
for nm, what, d in lib.controls.faults(s, sorted(CH.values())):
    okd, resd = verdict(d)
    v = "PASS" if okd else "FAIL"
    print(f"   {nm}: {v}  {what} | same as sealed: {sealed[nm] == (v, what)} | ", {k: (m == msgs, p[:1]) for k, (m, p) in resd.items()})
    fl[nm] = (what, d)
what, d = fl["shift"]
ch = [i for i, (a, b) in enumerate(zip(s, d)) if a != b]
lo, hi = ch[0], ch[-1]
print(f"##### {what}\n  changed clocks {lo}..{hi} ({len(ch)}); LINE there: clean {sorted({s[i] & 1 for i in ch})} damaged {sorted({d[i] & 1 for i in ch})}")
lib.show_edges(s, [0], lo - 1500, hi + 1500, "clean LINE")
lib.show_edges(d, [0], lo - 1500, hi + 1500, "damaged LINE")

def cells(t):
    """Messages as the spec's receiver sees them: [(start, header, [(pos, L, H, value)], gap)]."""
    w = [x & 1 for x in t[start:]]
    rs = ref._runs(w)
    out, pos, i = [], rs[0][1], 1
    while i < len(rs):
        hdr = rs[i][1]; st = pos; pos += hdr; i += 1
        cl = []
        gap = None
        while i < len(rs):
            L = rs[i][1]
            if L >= 1000:
                gap = L; pos += L; i += 1; break
            H = rs[i + 1][1]
            cl.append((pos + start, L, H, ref.classify(L, H)))
            pos += L + H; i += 2
        out.append((st + start, hdr, cl, gap))
    return out
cc, cd = cells(s), cells(d)
for (st, hdr, cl, gap), (st2, hdr2, cl2, gap2) in zip(cc, cd):
    for a, b in zip(cl, cl2):
        if a != b:
            mi = [x[0] for x in cc].index(st)
            ci = cl.index(a)
            print(f"  message #{mi} (starts clock {st}, {len(cl)} cells, data {msgs[mi]}), cell {ci}: clean LOW {a[1]} HIGH {a[2]} -> value {a[3]} (H/L {a[2]/a[1]:.4f});  damaged LOW {b[1]} HIGH {b[2]} -> value {b[3]} (H/L {b[2]/b[1]:.4f})")
    if hdr != hdr2:
        print("  header changed", hdr, hdr2)
W = {0: (4/15, 5/12), 1: (3/5, 15/16), 2: (16/15, 5/3), 3: (12/5, 15/4)}
print("  receiver ratio windows H/L by value:", {k: (round(a, 4), round(b, 4)) for k, (a, b) in W.items()})
# the sender's own tolerance in the clean recording: LOW and HIGH of a cell share one unit u
CELL = ref.CELL
worst = 0; us = []; hdrs = []; gaps = []; minrun = 10**9
for st, hdr, cl, gap in cc:
    hdrs.append(hdr); gaps.append(gap)
    minrun = min(minrun, hdr)
    for pos, L, H, v in cl:
        a, b = CELL[v]
        uL, uH = L / a, H / b
        us += [uL, uH]
        worst = max(worst, abs(uL - uH))
        minrun = min(minrun, L, H)
print(f"  CLEAN recording: {sum(len(c[2]) for c in cc)} cells in {len(cc)} messages; unit u from LOW and from HIGH: min {min(us):.2f} max {max(us):.2f} samples; "
      f"largest |L/a - H/b| inside one cell: {worst:.3f} samples; headers {sorted(set(hdrs))}; gaps between messages min {min(g for g in gaps[:-1])} samples; shortest run {minrun} samples")
# exactness: is every cell L == a*u and H == b*u for an integer u?
exact = all(L * CELL[v][1] == H * CELL[v][0] for _, _, cl, _ in cc for _, L, H, v in cl)
print("  CLEAN: every cell has exactly H*a == L*b (LOW and HIGH on the same unit, 0 samples off):", exact)
import collections
print("  CLEAN: (LOW, HIGH) pairs seen:", dict(collections.Counter((L, H) for _, _, cl, _ in cc for _, L, H, v in cl)))
for st, hdr, cl, gap in cd:
    for pos, L, H, v in cl:
        a, b = CELL[v]
        if L * b != H * a:
            print(f"  DAMAGED: cell at clock {pos}: LOW {L} = {L/a:.2f} per unit, HIGH {H} = {H/b:.2f} per unit: the two halves differ by {abs(L/a - H/b):.2f} samples per unit ({abs(L/a - H/b) / 50:.2f} us); H/L {H/L:.4f}, window for value {v}: {W[v][0]:.4f}..{W[v][1]:.4f}")
