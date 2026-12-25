import lib
proto = "ieee488"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto)); s = lib.expand(runs)
bits = sorted(H.CHANNELS.values())
print("edges per wire:", {lib.name(b): len(lib.edges_of(runs, b)) for b in bits})
fl = {n: (w, d) for n, w, d in lib.controls.faults(s, bits)}
for nm in ("flip", "shift"):
    what, d = fl[nm]
    print("\n#####", nm, ":", what)
    ch = [i for i, (a, b) in enumerate(zip(s, d)) if a != b]
    lo, hi = ch[0], ch[-1]
    print(f"  changed clocks {lo}..{hi} ({len(ch)}); bits changed: {sorted({lib.name(b) for i in ch for b in range(24) if (s[i] ^ d[i]) >> b & 1})}")
    print(f"  NRFD level there: clean {sorted({s[i] & 1 for i in ch})} damaged {sorted({d[i] & 1 for i in ch})}")
    lib.show_edges(s, [0, 1, 2, 3, 4], lo - 900, hi + 900, "clean (NRFD=uio0 NDAC=uio1 DAV=uio2 EOI=uio3 ATN=uio4)")
    lib.show_edges(d, [0], lo - 900, hi + 900, "damaged, NRFD only")
    lib.show_edges(s, list(range(5, 13)), lo - 900, hi + 900, "clean DIO1-8 (uio5-7, uo0-4)")
    # the decoder's view
    rc, rd = lib.decode(H, s), lib.decode(H, d)
    print("  all decoder outputs identical (every annotation, python and binary record, with positions):", rc == rd, len(rc))
    print("  limits clean:", H.limits(s, msgs), " damaged:", H.limits(d, msgs))
    # chip-driven lines identical?
    chipmask = (1 << 2) | (1 << 3) | (1 << 4) | (0xFF << 5)
    print("  chip-driven lines (DAV, EOI, ATN, DIO1-8) identical on every clock:", all((a ^ b) & chipmask == 0 for a, b in zip(s, d)))
