import lib
proto = "mdio"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto)); s = lib.expand(runs)
bits = sorted(H.CHANNELS.values())
print("edges per wire:", {lib.name(b): len(lib.edges_of(runs, b)) for b in bits})
fl = {n: (w, d) for n, w, d in lib.controls.faults(s, bits)}
what, d = fl["shift"]
print("#####", what)
ch = [i for i, (a, b) in enumerate(zip(s, d)) if a != b]
lo, hi = ch[0], ch[-1]
print(f"  changed clocks {lo}..{hi} ({len(ch)}); MDIO there: clean {sorted({s[i] & 1 for i in ch})} damaged {sorted({d[i] & 1 for i in ch})}")
lib.show_edges(s, [0, 8], lo - 120, hi + 160, "clean (MDIO=uio0, MDC=uo0)")
lib.show_edges(d, [0], lo - 120, hi + 160, "damaged MDIO")
def rises(t):
    return [i for i in range(1, len(t)) if (t[i] >> 8) & 1 and not (t[i - 1] >> 8) & 1]
rc = rises(s)
bc = [s[i] & 1 for i in rc]; bd = [d[i] & 1 for i in rc]
diff = [k for k, (a, b) in enumerate(zip(bc, bd)) if a != b]
print("  rising MDC edges:", len(rc), "; MDIO sampled at rising MDC differs at edge indices:", diff, [rc[k] for k in diff])
# frame structure around: find frames (after >= 32 ones, first 0)
frames, ones, k = [], 0, 0
while k < len(rc):
    if bc[k]:
        ones += 1; k += 1; continue
    if ones >= 32 and k + 31 < len(rc):
        frames.append((k, ones)); k += 32
    else:
        k += 1
    ones = 0
print("  frames (index of ST bit, ones before it):", frames)
print("  ones after the last frame:", len(rc) - (frames[-1][0] + 32), "MDC rising edges remain, all MDIO=1:", all(bc[frames[-1][0] + 32:]))
for k in diff:
    f = max((x for x in frames if x[0] <= k), default=None)
    nxt = min((x for x in frames if x[0] > k), default=None)
    print(f"  differing edge {k} at clock {rc[k]}: clean {bc[k]} damaged {bd[k]}; frame before starts at edge {f[0] if f else None} (bit {k - f[0] if f else None} of 32, so {k - f[0] - 32 if f else None} MDC cycles after its last bit); next frame ST at edge {nxt[0] if nxt else None} with {nxt[1] if nxt else None} ones before")
# MDC spacing
per = sorted({b - a for a, b in zip(rc, rc[1:])})
print("  MDC rising-to-rising spacings (clocks):", per[:10], "...", per[-5:])
fa = [i for i in range(1, len(s)) if not (s[i] >> 8) & 1 and (s[i - 1] >> 8) & 1]
print("  MDC high times:", sorted({f - max(x for x in rc if x < f) for f in fa}), "low times (first 6 distinct):", sorted({r_ - max(x for x in fa if x < r_) for r_ in rc if any(x < r_ for x in fa)})[:6])
resc, resd = lib.decode(H, s), lib.decode(H, d)
A = lambda res: [(ss, es, dd[0], dd[1][0]) for ss, es, _, k, dd in res if k == "ann"]
ac, ad = A(resc), A(resd)
print("  decoder annotations: clean", len(ac), "damaged", len(ad), "; identical:", ac == ad)
import difflib
sc = [f"{x}" for x in ac]; sd = [f"{x}" for x in ad]
for ln in difflib.unified_diff(sc, sd, lineterm="", n=2):
    print("     ", ln)
print("  limits clean:", H.limits(s, msgs), "damaged:", H.limits(d, msgs))
print("  messages:", msgs)
