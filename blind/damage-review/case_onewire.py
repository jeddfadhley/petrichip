import lib, difflib
proto = "onewire_link"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto)); s = lib.expand(runs)
bits = sorted(H.CHANNELS.values())
ok, facts = lib.verdict(H, s, msgs)
print("clean ok", ok, "samples", len(s))
sealed = {n: (v, w) for n, v, w in r["wire_faults"]}
fl = {}
for nm, what, d in lib.controls.faults(s, bits):
    okd, f = lib.verdict(H, d, msgs)
    v = "PASS" if okd else "FAIL"
    print(f"   {nm}: {v}  {what} | same as sealed: {sealed[nm] == (v, what)} | texts {f['texts_right']}/{f['texts_expected']} decoded {f['texts_decoded']} warnings {f['warnings'][:1]} limits {f['limits'][:2]}")
    fl[nm] = (what, d, f)
what, d, f = fl["shift"]
ch = [i for i, (a, b) in enumerate(zip(s, d)) if a != b]
lo, hi = ch[0], ch[-1]
print(f"##### {what}\n  changed clocks {lo}..{hi} ({len(ch)}); line there: clean {sorted({s[i] & 1 for i in ch})} damaged {sorted({d[i] & 1 for i in ch})}")
lib.show_edges(s, [0], lo - 12000, hi + 12000, "clean 1-Wire line (uio0)")
lib.show_edges(d, [0], lo - 4000, hi + 4000, "damaged")
US = 50
def lows(t):
    return [(st, n) for lvl, st, n in H._runs(t) if lvl == 0 and st > 0]
lc, ld = lows(s), lows(d)
print("  low pulses: clean", len(lc), "damaged", len(ld))
for k, (a, b) in enumerate(zip(lc, ld)):
    if a != b:
        prev_c, prev_d = lc[k - 1], ld[k - 1]
        nxt_c, nxt_d = lc[k + 1], ld[k + 1]
        print(f"  low #{k}: clean starts {a[0]} lasts {a[1]} clocks = {a[1] / US:.2f} us ; damaged starts {b[0]} lasts {b[1]} clocks = {b[1] / US:.2f} us")
        print(f"     slot before it (falling edge to falling edge): clean {(a[0] - prev_c[0]) / US:.2f} us, damaged {(b[0] - prev_d[0]) / US:.2f} us (limit >= 61 us)")
        print(f"     recovery before it (released time): clean {(a[0] - prev_c[0] - prev_c[1]) / US:.2f} us, damaged {(b[0] - prev_d[0] - prev_d[1]) / US:.2f} us (limit >= 1 us)")
        print(f"     this slot (its falling edge to the next falling edge): clean {(nxt_c[0] - a[0]) / US:.2f} us, damaged {(nxt_d[0] - b[0]) / US:.2f} us (limit >= 61 us)")
        print(f"     recovery after it: clean {(nxt_c[0] - a[0] - a[1]) / US:.2f} us, damaged {(nxt_d[0] - b[0] - b[1]) / US:.2f} us (limit >= 1 us)")
resc, resd = facts["_res"], f["_res"]
A = lambda res: [(ss, es, dd[0], dd[1][0]) for ss, es, _, k, dd in res if k == "ann"]
ac, ad = A(resc), A(resd)
print("  decoder annotations: clean", len(ac), "damaged", len(ad), "; identical:", ac == ad)
for ln in list(difflib.unified_diff([str(x) for x in ac], [str(x) for x in ad], lineterm="", n=1))[:30]:
    print("     ", ln)
# summary of the clean recording's slot timings
w1 = [n for st, n in lc if n < 15 * US]
w0 = [n for st, n in lc if 15 * US <= n < 300 * US and n >= 60 * US]
pres = [n for st, n in lc if 15 * US <= n < 300 * US and n < 60 * US]
rst = [n for st, n in lc if n >= 300 * US]
print(f"  CLEAN: write-1 lows {len(w1)}: {min(w1) / US:.2f}..{max(w1) / US:.2f} us (limit 1 <= t < 15); lows 60..300 us {len(w0)}: {min(w0) / US:.2f}..{max(w0) / US:.2f} us (write-0 limit 60 <= t < 120; includes presence pulses of 120 us); other {len(pres)}; resets {len(rst)}: {min(rst) / US:.1f}..{max(rst) / US:.1f} us")
import collections
print("  CLEAN: low lengths (clocks: count):", dict(sorted(collections.Counter(n for st, n in lc).items())))
gaps = [(b[0] - a[0], a[1], b[0] - a[0] - a[1]) for a, b in zip(lc, lc[1:])]
sl = [g for g in gaps if g[1] < 300 * US and g[0] < 20000]
print("  CLEAN: slot lengths fall-to-fall (clocks: count), slots followed by another low within 400 us:", dict(sorted(collections.Counter(g[0] for g in sl).items())))
print("  CLEAN: released time after a low (clocks: count), same set:", dict(sorted(collections.Counter(g[2] for g in sl).items())))
