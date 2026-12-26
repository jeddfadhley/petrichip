"""Write demos/living-dish/data.js: what the grower really did, for the page to draw.
python3 demos/living-dish/make_data.py [--check]     (seed "dish 950": a demo, not evaluation data)

Nothing here decides anything. sw/grower/watch.py records one normal run of the grower, build.py's saved
frames give the net after each step, pncheck checks the net and sw/petri/model.py runs it."""
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "sw"))
from grower import build as B  # noqa: E402
from grower import grow as G  # noqa: E402
from grower import signals as S  # noqa: E402
from grower.run import PIN, pncheck  # noqa: E402
from grower.watch import watch  # noqa: E402
from petri import Model, asm, config as C, regmap  # noqa: E402

LEAD, TAIL = 16, 24
SPI_WRITE = 200         # one register write: 24 bits at 6 MHz, in 50 MHz clocks
SHOW = [("fern", "Fern", S.SIGNALS["fern"], "fern"), ("moth", "Moth", S.SIGNALS["moth"], "moth"),
        ("parity", "Check bit", S.line(parity=True), None)]


def follow(a, b, fuzzy):
    """Which cell of b each cell of a is: walk both nets from REST along rows that do the same."""
    m, todo = {B.REST: B.REST}, [B.REST]
    while todo:
        x = todo.pop(0)
        for ln in [q for q in a["links"] if q.src == x]:
            for lm in [q for q in b["links"] if q.src == m[x]]:
                same = (ln.act, ln.bit, ln.fifo, ln.shift) == (lm.act, lm.bit, lm.fifo, lm.shift)
                if same and (fuzzy or ln.d == lm.d) and ln.dst not in m:
                    m[ln.dst] = lm.dst
                    todo.append(ln.dst)
    return m


def recordings(sig):
    rng = random.Random("dish 950")
    return [S.record(sig, rng, 2, 3) for _ in range(8)]


def ps(x):
    return [list(p) for p in x]


def row(q):
    return dict(a=q.src, b=q.dst, d=q.d, act=q.act, bit=q.bit, fifo=q.fifo, shift=q.shift, ctr=list(q.ctr))


def prefix_frames(chain):
    """The growth frames build() saves, for a chain it never finishes (a refusal). Same calls as build.build."""
    out = []
    for i in range(1, len(chain.splits) + 1):
        g = B.Graph()
        t = B.Tip(B.REST, 1, fifo="load")
        for lv, n in chain.opening:
            t = g.piece([t], lv, n)
        if i == 1:
            g.snapshot("opening")
        B._splits(g, t, chain, i)
        g.tidy()
        g.snapshot(f"split {i}")
        out += g.frames
    return out


def grown_steps(frames, base):
    """For each growth frame, which cells and rows of `base` it has. Raises if a frame holds anything base does not."""
    steps, what = [], lambda q: (q.act, q.bit, q.fifo, q.shift)
    for f in frames:
        m = follow(f, base, True)
        assert set(m) == set(f["cells"]) and len(set(m.values())) == len(m), f["title"]
        rows = []
        for q in f["links"]:
            hit = [i for i, z in enumerate(base["links"]) if (z.src, z.dst) == (m[q.src], m[q.dst]) and what(z) == what(q)]
            assert len(hit) == 1, (f["title"], q)
            rows += hit
        assert len(set(rows)) == len(rows)
        steps.append(dict(title=f["title"], cells=sorted(m.values()), rows=sorted(rows)))
    for a, b in zip(steps, steps[1:]):
        assert set(a["cells"]) <= set(b["cells"]) and set(a["rows"]) <= set(b["rows"])      # growth only adds
    return steps


def host_writes(msg):
    """What the host sends over the chip's one SPI port, a whole write apart: each byte into the queue while the
    engine is stopped, then RUN on the clock before the message begins. Clocks before 0 are not drawn."""
    on = LEAD - 1
    return [[on - SPI_WRITE * (len(msg) - i), "byte", b] for i, b in enumerate(msg)] + [[on, "run", C.CTRL_RUN]]


def chip_wire(text, writes, clocks):
    """The wire of the net on sw/petri/model.py, from clock 0, with exactly those writes."""
    m, rm, out = Model(C.FEAT_SAFE), regmap(C.FEAT_SAFE), bytearray()
    m.load(asm.assemble(text, C.FEAT_SAFE), run=False)
    due, n = {t: (rm["CTRL"] if what == "run" else rm["CHAN"] + 1, v) for t, what, v in writes}, len(writes) - 1
    assert n <= C.FEAT_SAFE.fifo_depth, "the message does not fit the queue"
    for t in range(writes[0][0], clocks):
        if t in due:
            m.reg_write(*due[t])
        r = m.step(0)
        assert t >= writes[-1][0] or not r.fired
        if t == writes[-1][0]:
            assert len(m.chans[0].tx) == n
        if t >= 0:
            out.append(r.pins_out >> PIN & 1)
    assert not m.faults
    return bytes(out)


def one(key, title, sig, text):
    recs = recordings(sig)
    out, t = watch(recs)
    d = dict(key=key, title=title, rest=sig[0], recordings=[dict(wire=ps(G.pieces(bytes(w))), bytes=m) for w, m in recs],
             guess=t.guess, tried=t.tried, how=t.how, starts=[list(s) for s in t.starts], forks=t.forks, joins=t.joins,
             stop=t.stop, order=t.order,
             splits=[dict(bit=b, between=ps(bt), one=ps(o), zero=ps(z)) for b, bt, o, z in t.splits])
    if isinstance(out, G.Refused):
        first = t.splits[0][1]
        i, s = t.starts[0]
        w = bytes(recs[i][0])
        lead = G.pieces(w[w.find(1 - w[0]):s])
        chain = G.Chain(sig[0], G.joined(lead + first), ((t.splits[0][0], (), *t.splits[0][2:]),) + t.splits[1:], (), ())
        frames = prefix_frames(chain)
        base = frames[-1]
        d.update(ok=False, kind=out.kind, why=str(out), opening=ps(chain.opening), cells=base["cells"],
                 rows=[row(q) for q in base["links"]], grow=grown_steps(frames, base), folds=[])
        return d
    net, chain = out.net, out.chain
    at = next(i for i, f in enumerate(net.frames) if f["title"] == "whole byte")
    base = net.frames[at]
    folds, prev = [], base
    for f in net.frames[at + 1:]:
        if f["cells"] != prev["cells"] or f["links"] != prev["links"]:           # a frame that changed nothing is not shown
            folds.append(dict(title=f["title"], cells=f["cells"], rows=[row(q) for q in f["links"]],
                              moved={str(k): v for k, v in f["moved"].items()}, saved=len(prev["cells"]) - len(f["cells"])))
        prev = f
    checks, states = pncheck(net.text)
    msg = list(text.encode())
    assert msg not in [m for _, m in recs]
    want = S.levels(sig, msg, LEAD, TAIL)
    writes = host_writes(msg)
    got = chip_wire(net.text, writes, len(want))
    assert got == want
    d.update(ok=True, opening=ps(chain.opening), parting=ps(chain.parting), closing=ps(chain.closing),
             cells=base["cells"], rows=[row(q) for q in base["links"]], grow=grown_steps(net.frames[:at + 1], base), folds=folds,
             pn=net.text, places=net.places, net_rows=net.rows, names={str(k): v for k, v in net.names.items()},
             checks=[list(c) for c in checks], states=states,
             run=dict(text=text, bytes=msg, host=writes, clocks=len(want), want=ps(G.pieces(want)), model=ps(G.pieces(got))))
    return d


def data():
    return "/* Generated by demos/living-dish/make_data.py from real runs of the grower. Do not edit. */\nwindow.LIVING = " + \
        json.dumps([one(*s) for s in SHOW], separators=(",", ":")) + ";\n"


if __name__ == "__main__":
    path = os.path.join(HERE, "data.js")
    if "--check" in sys.argv:
        sys.exit(0 if open(path).read() == data() else "demos/living-dish/data.js is stale")
    open(path, "w").write(data())
