"""Reviewer's extra measurement (NOT a pre-registered control): how many single data-bit
errors would the guess_bitrate hidden test accept in this run? One data bit cell (1600
clocks) inverted at a time. The decoder is edge-driven, so its texts are computed from the
edge list (its rule: a text for every new shortest edge spacing); a random sample is
checked against the real verdict() on the full trace."""
import random
import lib
proto = "guess_bitrate"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto)); s = lib.expand(runs)
BIT = 1600
want = list(H.expected(msgs))
starts, i, n = [], 1, len(s)
while i < n:
    if s[i - 1] & 1 and not s[i] & 1:
        starts.append(i); i += int(9.5 * BIT)
    else:
        i += 1
flat = [b for m in msgs for b in m]
assert len(starts) == len(flat)
def levels(byte):
    return [0] + [(byte >> k) & 1 for k in range(8)] + [1]
def edges_for(bytes_):
    ed, lvl = [], 1
    for st, b in zip(starts, bytes_):
        for k, v in enumerate(levels(b)):
            if v != lvl:
                ed.append(st + k * BIT); lvl = v
    return ed
def texts(ed):
    out, best = [], None
    for a, c in zip(ed, ed[1:]):
        d = c - a
        if best is None or d < best:
            best = d; out.append("%d" % int(50e6 / float(d)))
    return out
clean_edges = [t for t, _ in lib.edges_of(runs, 0)]
assert edges_for(flat) == clean_edges, "edge model does not reproduce the recording"
assert texts(clean_edges) == want
accepted = []
for ci in range(len(flat)):
    for k in range(8):
        b2 = list(flat); b2[ci] ^= 1 << k
        if texts(edges_for(b2)) == want:
            accepted.append((ci, k))
tot = len(flat) * 8
print(f"single data-bit errors whose bit-rate texts stay {want}: {len(accepted)} of {tot}")
# check a sample against the real judge rule on the real trace (both outcomes)
rng = random.Random("reviewer-sample")
acc = set(accepted)
sample = rng.sample(sorted(acc), 12) + rng.sample([(c, k) for c in range(len(flat)) for k in range(8) if (c, k) not in acc], min(12, tot - len(acc)))
agree = 0
for ci, k in sample:
    lo = starts[ci] + (1 + k) * BIT
    d = lib.controls.set_bit(s, lo, lo + BIT, 0)
    ok, f = lib.verdict(H, d, msgs)
    agree += ok == ((ci, k) in acc)
    if ok != ((ci, k) in acc):
        print("   DISAGREE", ci, k, ok, f["limits"][:1], f["got"])
print(f"real verdict() on {len(sample)} of them (12 predicted PASS, {len(sample) - 12} predicted FAIL): agrees on {agree}")
# by position in the run
first31250 = next(i for i, (a, c) in enumerate(zip(clean_edges, clean_edges[1:])) if c - a == BIT)
ci31250 = max(i for i, st in enumerate(starts) if st <= clean_edges[first31250])
print(f"first 1-bit spacing in the clean run is in character #{ci31250}; accepted errors in characters before it: {sum(1 for c, k in accepted if c < ci31250)} of {ci31250 * 8}; at or after it: {sum(1 for c, k in accepted if c >= ci31250)} of {(len(flat) - ci31250) * 8}")
