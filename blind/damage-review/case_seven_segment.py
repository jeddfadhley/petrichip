import bisect
import lib
proto = "seven_segment"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto))
bits = sorted(H.CHANNELS.values())
ed = {b: [t for t, _ in lib.edges_of(runs, b)] for b in bits}
print("edges per wire:", {lib.name(b): len(ed[b]) for b in bits})
order = sorted(bits, key=lambda b: -len(ed[b]))
busy = order[0]
data = order[1] if len(order) > 1 and len(ed[order[1]]) >= 3 else busy
print("busiest wire:", lib.name(busy), "; 'data' wire (second busiest):", lib.name(data))
de, be_all = ed[data], ed[busy]
rows, ok_any = [], False
for k in range(len(de) - 1):
    e, nxt = de[k], de[k + 1]
    j = bisect.bisect_right(be_all, e)
    be = be_all[j:j + 2]
    if len(be) < 2:
        rows.append((e, nxt - e, None, "fewer than two later edges on the busiest wire")); continue
    d = be[1] - e + 1
    rows.append((e, nxt - e, d, "room" if nxt - e > d else "no room"))
    ok_any |= nxt - e > d
print(f"{lib.name(data)} edges: {len(de)}; for each, clocks to its own next edge vs clocks needed to pass the next two {lib.name(busy)} edges:")
import collections
c = collections.Counter(x[3] for x in rows)
print("  ", dict(c), "; any edge with room:", ok_any)
for x in rows[:12]:
    print("   edge at", x[0], ": next", lib.name(data), "edge after", x[1], "clocks; needs", x[2], "->", x[3])
# how the wires move together: at each uio4 edge, which other wires change within 8 clocks
allch = sorted({t for b in bits for t in ed[b]})
print("distinct clocks with any segment edge:", len(allch))
grp, cur = [], [allch[0]]
for t in allch[1:]:
    if t - cur[-1] <= 16:
        cur.append(t)
    else:
        grp.append(cur); cur = [t]
grp.append(cur)
print("pattern changes (edges within 16 clocks grouped):", len(grp), "; span of a group in clocks (max):", max(g[-1] - g[0] for g in grp))
gaps = [b[0] - a[-1] for a, b in zip(grp, grp[1:])]
print("time between pattern changes (clocks): min", min(gaps), "max", max(gaps), "distinct", sorted(set(gaps))[:12])
# runs of uio4 and uio0
for b in (busy, data):
    rl = [y - x for x, y in zip(ed[b], ed[b][1:])]
    print(lib.name(b), "run lengths between its edges (distinct, clocks):", sorted(set(rl))[:14])
