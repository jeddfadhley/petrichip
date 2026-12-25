import lib
proto = "guess_bitrate"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto)); s = lib.expand(runs)
fl = {n: (w, d) for n, w, d in lib.controls.faults(s, sorted(H.CHANNELS.values()))}
what, d = fl["flip"]
print(what)
print("messages:", msgs)
print("expected texts:", H.expected(msgs))
BIT = 1600
def uart(s, bit=0):
    """Independent 8N1 receiver: start = falling edge while idle; sample each cell at its middle."""
    out, i, n = [], 1, len(s)
    while i < n:
        if (s[i - 1] >> bit) & 1 and not (s[i] >> bit) & 1:
            cells = [(s[i + int((k + 0.5) * BIT)] >> bit) & 1 for k in range(10)]
            val = sum(b << k for k, b in enumerate(cells[1:9]))
            out.append((i, val, cells[9]))
            i += int(9.5 * BIT)      # resume in the stop cell
        else:
            i += 1
    return out
flat = [b for m in msgs for b in m]
uc, ud = uart(s), uart(d)
print("bytes on the clean wire == messages:", [v for _, v, _ in uc] == flat, len(uc), len(flat), "all stop bits 1:", all(st for _, _, st in uc))
print("bytes on the damaged wire == messages:", [v for _, v, _ in ud] == flat, len(ud), "all stop bits 1:", all(st for _, _, st in ud))
for k, (a, b) in enumerate(zip(uc, ud)):
    if a != b:
        # which message
        m, j, c = 0, k, 0
        for mi, mm in enumerate(msgs):
            if j < len(mm):
                m = mi; break
            j -= len(mm)
        print(f"character #{k} (message {m}, byte {j}), start bit at clock {a[0]}: clean 0x{a[1]:02X} = {a[1]:08b}, damaged 0x{b[1]:02X} = {b[1]:08b}; "
              f"damage covers clocks 691348..692947 = bit cell {(691348 - a[0]) / BIT:.2f}..{(692948 - a[0]) / BIT:.2f} after the start edge")
lib.show_edges(s, [0], 686000, 706000, "clean")
lib.show_edges(d, [0], 686000, 706000, "flip")
for nm, t in (("clean", s), ("flip", d)):
    res = lib.decode(H, t)
    print(nm, "annotations:", [(ss, es, dd[1][0]) for ss, es, _, k, dd in res if k == "ann"], "limits:", H.limits(t, msgs))
# shortest spacing before the damaged area, clean
ed = lib.edges_s(s, 0)
sp = [(b[0] - a[0], a[0]) for a, b in zip(ed, ed[1:])]
print("shortest edge spacing before clock 691348:", min(x for x in sp if x[1] < 689748))
print("edge spacings in the clean trace (count by length in bits):", sorted({(x[0] / BIT) for x in sp if x[0] < 20 * BIT}))
# is every edge of the damaged copy on the bit grid of its character? (what limits() checks)
print("clean: character start spacing min:", min(b[0] - a[0] for a, b in zip(uc, uc[1:])))
