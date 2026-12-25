import lib
proto = "parallel"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto)); s = lib.expand(runs)
bits = sorted(H.CHANNELS.values())
print("edges per wire:", {lib.name(b): len(lib.edges_of(runs, b)) for b in bits}, "; Busy (ui0, not a decoder channel):", len(lib.edges_of(runs, 16)))
fl = {n: (w, d) for n, w, d in lib.controls.faults(s, bits)}
for nm in ("flip", "shift"):
    what, d = fl[nm]
    print("\n#####", nm, ":", what)
    ch = [i for i, (a, b) in enumerate(zip(s, d)) if a != b]
    lo, hi = ch[0], ch[-1]
    print(f"  changed clocks {lo}..{hi} ({len(ch)}); bits changed: {sorted({lib.name(b) for i in ch for b in range(24) if (s[i] ^ d[i]) >> b & 1})}")
    print(f"  nAck (ui1) level there: clean {sorted({s[i] >> 17 & 1 for i in ch})} damaged {sorted({d[i] >> 17 & 1 for i in ch})}")
    lib.show_edges(s, [8, 16, 17], lo - 1500, hi + 1500, "clean (nStrobe=uo0, Busy=ui0, nAck=ui1)")
    lib.show_edges(d, [17], lo - 1500, hi + 1500, "damaged, nAck only")
    lib.show_edges(s, list(range(8)), lo - 1500, hi + 1500, "clean D0-D7")
    rc, rd = lib.decode(H, s), lib.decode(H, d)
    print("  all decoder records identical with positions:", rc == rd, len(rc), len(rd))
    tc = [(ss, es, dd[1][0]) for ss, es, _, k, dd in rc if k == "ann"]
    td = [(ss, es, dd[1][0]) for ss, es, _, k, dd in rd if k == "ann"]
    print("  annotation texts identical:", [x[2] for x in tc] == [x[2] for x in td], "; positions differing:", [(a, b) for a, b in zip(tc, td) if a != b][:6])
    if len(tc) != len(td):
        print("  counts", len(tc), len(td))
    print("  limits clean:", H.limits(s, msgs), " damaged:", H.limits(d, msgs)[:3])
    chipmask = 0xFF | (1 << 8)
    print("  chip-driven lines (D0-D7, nStrobe) identical on every clock:", all((a ^ b) & chipmask == 0 for a, b in zip(s, d)))
