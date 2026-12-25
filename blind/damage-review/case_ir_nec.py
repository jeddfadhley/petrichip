import math, sys, time, bisect
import lib
proto = "ir_nec"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto))
BIT = 8
ed = lib.edges_of(runs, BIT)                 # [(clock, new level)]
de = [t for t, _ in ed]
total = sum(n for _, n in runs)
print("samples", total, "json clocks", r["clocks"], "edges on uo0", len(de), "messages", msgs)
# controls.faults(), shift rule for one wire, replayed on the edge list
rr = [(a, b - a) for a, b in zip(de, de[1:])]
T = min(length for _, length in rr)
done = None
for k in sorted(range(len(de) - 1), key=lambda k: (abs(k - len(de) // 2), k)):
    e, nxt = de[k], de[k + 1]
    d = max(1, math.ceil(0.6 * T))
    if nxt - e > d:
        before = 1 - ed[k][1]
        done = (e, d, before, k)
        break
e, d, before, k = done
what = f"uo0 edge at clock {e} moved {d} clocks later (0.6 T, T = {T} clocks)"
sealed = {n: (v, w) for n, v, w in r["wire_faults"]}
print("regenerated:", what, "| equals the sealed description:", what == sealed["shift"][1], "| edge is", "rising" if ed[k][1] else "falling", "| level held:", before)
print("edges around it (clean):")
for j in range(k - 6, k + 8):
    print(f"   clock {ed[j][0]:>9} uo0 -> {ed[j][1]}   (+{ed[j][0] - ed[j - 1][0]})")
US = 50.0
def expand_window(lo, hi):
    out, t = [], 0
    for v, n in runs:
        a, b = max(t, lo), min(t + n, hi)
        if b > a:
            out.extend([v] * (b - a))
        t += n
        if t >= hi:
            break
    return out
# the frame around the damage: from 0.3 s... find the bursts of the whole trace from the run list (as limits() does)
def bursts_from_runs():
    """hidden._bursts on the run list instead of the sample list (same rule)."""
    rl, pos = [], 0
    for v, n in runs:
        lv = (v >> BIT) & 1
        if rl and rl[-1][0] == lv:
            rl[-1][2] += n
        else:
            rl.append([lv, pos, n])
        pos += n
    out, cur = [], None
    for lv, st, n in rl:
        if lv == 1:
            if cur is None:
                cur = ([], [])
            cur[0].append(st); cur[1].append(n)
        elif cur is not None and n > H.BURST_GAP:
            out.append(cur); cur = None
    if cur is not None:
        out.append(cur)
    return out
bc = bursts_from_runs()
def meas_of(bursts):
    m = []
    for rises, highs in bursts:
        per = [b - a for a, b in zip(rises, rises[1:])]
        full = per[1:] or per
        m.append((rises[0], rises[-1] - rises[0] + sum(full) / len(full), per, highs))
    return m
mc = meas_of(bc)
bi = max(i for i, m in enumerate(mc) if m[0] <= e)
print(f"bursts in the clean trace: {len(mc)}; the moved edge is the first rising edge of burst #{bi} (starts {mc[bi][0]})" if mc[bi][0] == e else f"moved edge inside burst #{bi} which starts {mc[bi][0]}")
# which frame and bit
items = H._items(msgs)
kk, idx = 0, None
for i, (kind, bl) in enumerate(items):
    if kk <= bi < kk + len(bl):
        idx, j = i, bi - kk
        break
    kk += len(bl)
fm = [i for i, (kind, _) in enumerate(items) if kind == "frame"]
print(f"   = transmission #{idx} ({items[idx][0]}), burst {j} of {len(items[idx][1])} (burst 0 = 9 ms leader, bursts 1..32 = data bits 0..31, 33 = final); nominal mark {items[idx][1][j][0] / US:.1f} us, nominal space before it {items[idx][1][j - 1][1] / US:.1f} us")
if items[idx][0] == "frame":
    mi = fm.index(idx)
    print(f"   message #{mi}: {msgs[mi]}, data bit {j - 1} of 32, wire bits {H._bits(msgs[mi])}")
def show(tag, m_prev, m_this, m_next):
    s0, d0, per0, hi0 = m_prev; s1, d1, per1, hi1 = m_this; s2, d2, per2, hi2 = m_next
    print(f"   {tag}: mark of burst {j}: {d1 / US:.2f} us (carrier periods: first {per1[0]}, others {sorted(set(per1[1:]))}; high times {sorted(set(hi1))}); space before it: {(s1 - (s0 + d0)) / US:.2f} us; space after it: {(s2 - (s1 + d1)) / US:.2f} us; start-to-start from the burst before: {(s1 - s0) / US:.2f} us, to the next: {(s2 - s1) / US:.2f} us")
show("clean  ", mc[bi - 1], mc[bi], mc[bi + 1])
# damaged burst: first rise moved by d, first high shortened
rises, highs = bc[bi]
r2, h2 = [rises[0] + d] + rises[1:], [highs[0] - d] + highs[1:]
md = meas_of([(r2, h2)])[0]
show("damaged", mc[bi - 1], md, mc[bi + 1])
mark, space_before = items[idx][1][j][0], items[idx][1][j - 1][1]
tol = lambda nom: H.TOL * nom + H.P_CARRIER
print(f"   hidden-test limits: mark {mark / US:.1f} +- {tol(mark) / US:.1f} us; space before {space_before / US:.1f} +- {tol(space_before) / US:.1f} us; carrier period {0.95 * H.P_CARRIER:.0f}..{1.05 * H.P_CARRIER:.0f} clocks, first period of a burst not judged; sigrok decoder: start-to-start within +-8 % of {1125 if space_before < 60000 else 2250} us")
sys.stdout.flush()
if "--full" in sys.argv:
    t0 = time.time()
    s = lib.expand(runs)
    m = 1 << BIT
    same = {}
    orig = s[e:e + d]
    for i in range(e, e + d):
        v = s[i] | m if before else s[i] & ~m
        s[i] = same.setdefault(v, v)
    changed = sum(1 for a, b in zip(orig, s[e:e + d]) if a != b)
    print(f"full trace expanded ({time.time() - t0:.0f} s); damage applied in place to clocks {e}..{e + d - 1}, {changed} samples changed")
    sys.stdout.flush()
    ok, f = lib.verdict(H, s, msgs)
    print(f"FULL damaged trace, judge.py's verdict rule: ok={ok}; texts {f['texts_right']}/{f['texts_expected']} decoded {f['texts_decoded']}; warnings {f['warnings']}; limits {f['limits']}; got == sealed json got: {f['got'] == r['got']} ({time.time() - t0:.0f} s)")
    # decoder records near the damage
    res = f["_res"]
    near = [(ss, es, dd[0], dd[1][0]) for ss, es, _, kd, dd in res if kd == "ann" and e - 400000 <= ss <= e + 300000]
    print("   decoder annotations of the damaged copy around the edge:")
    for x in near:
        print("     ", x)
