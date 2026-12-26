"""Watch one run of the grower without changing it.

watch(recordings) runs grow.grow() as it is and returns (Grown or Refused, Trace).
The learner's own functions do all the work. This file only writes down their calls, in order,
and puts the originals back afterwards. test_living_dish.py checks that the net
is the same with and without a watcher.

Trace of the guess that was kept (or, for a refusal, of the guess that got furthest):
  guess      its number, counting from 1
  tried      guesses that were grown in all
  how        the way of lining up the bytes
  starts     [(recording, clock)] of every byte's cursor
  splits     the splits it accepted, as grow.py stores them
  forks      per split: every cursor at the clock where the bytes part
  joins      per split: every cursor where they agree again
  aside      growth steps of this guess that led nowhere
  order      what the grower did, as short words: guess, opening, fork, join, whole, build, self-check, refused
"""
from dataclasses import dataclass, field

from . import build as B
from . import grow as G
from . import run as R


@dataclass
class Trace:
    guess: int = 0
    tried: int = 0
    how: str = ""
    starts: list = field(default_factory=list)
    splits: tuple = ()
    forks: list = field(default_factory=list)
    joins: list = field(default_factory=list)
    stop: list = field(default_factory=list)    # refusals: the cursors where the best guess gave up, if it says
    aside: int = 0
    order: list = field(default_factory=list)


class _Log:
    def __init__(self):
        self.runs, self.how, self.found, self.best, self.after = 0, "", [], None, []


def watch(recordings):
    log = _Log()
    Growth, guesses, grow, build, check = G._Growth, G._guesses, G.grow, B.build, R.self_check
    depth = [0]

    class Seen(Growth):
        def run(self):
            if depth[0] > 1:                    # the search for one bad recording is a run inside the run
                return super().run()
            log.runs += 1
            self.calls = []
            try:
                return super().run()
            finally:
                me = dict(guess=log.runs, how=log.how, starts=[(o[4], o[1]) for o in self.occ], calls=self.calls, best=self.best)
                if self.found:
                    log.found.append(dict(me, found=[f[0] for f in self.found]))
                if log.best is None or self.best[:2] > log.best["best"][:2]:
                    log.best = me

        def step(self, cur, splits, seen, way):
            if depth[0] == 1:
                self.calls.append(("step", splits, list(cur), None))
            return super().step(cur, splits, seen, way)

        def split(self, cur, splits, seen, way, bit, mine, between):
            if depth[0] == 1:
                self.calls.append(("fork", splits, list(cur), bit))
            return super().split(cur, splits, seen, way, bit, mine, between)

    def seen_guesses(recs, wires):
        for g in guesses(recs, wires):
            if depth[0] == 1:
                log.how = g[0]
            yield g

    def seen_grow(*a, **k):
        depth[0] += 1
        try:
            return grow(*a, **k)
        finally:
            depth[0] -= 1

    def seen_build(chain):
        if depth[0] == 1:
            log.after.append("build")
        return build(chain)

    def seen_check(net, recs):
        if depth[0] == 1:
            log.after.append("self-check")
        return check(net, recs)

    G._Growth, G._guesses, G.grow, B.build, R.self_check = Seen, seen_guesses, seen_grow, seen_build, seen_check
    try:
        out = G.grow(recordings)
    except G.Refused as e:
        out = e
    finally:
        G._Growth, G._guesses, G.grow, B.build, R.self_check = Growth, guesses, grow, build, check
    return out, _trace(out, log)


def _trace(out, log):
    t = Trace(tried=log.runs)
    if isinstance(out, G.Refused):
        me = log.best
        if me is None:
            t.order = ["refused"]
            return t
        n = max(me["best"][0], 0)
        far = [c for c in me["calls"] if c[0] == "step" and len(c[1]) == n]
        splits = max(far, key=lambda c: sum(c[2]))[1]
    else:
        def first(m):                           # the chain stores the first `between` with the opening
            return next((s for s in m["found"] if len(s) == len(out.chain.splits)
                         and s[1:] == out.chain.splits[1:] and s[0][0] == out.chain.splits[0][0]
                         and s[0][2:] == out.chain.splits[0][2:]), None)
        me = next(m for m in log.found if m["how"] == out.how and first(m))
        splits = first(me)
    t.guess, t.how, t.starts, t.splits = me["guess"], me["how"], me["starts"], splits
    on = 0
    t.order = ["guess"]
    for kind, at, cur, bit in me["calls"]:
        n = len(at)
        if at != splits[:n]:
            continue
        if kind == "step":
            on += 1
            if n == 0:
                t.order.append("opening")
            else:
                t.joins.append(cur)
                t.order.append("join")
        elif n < len(splits) and bit == splits[n][0]:
            t.forks.append(cur)
            t.order.append("fork")
    if isinstance(out, G.Refused) and isinstance(me["best"][3], dict):
        t.stop = [c for _, c in me["best"][3]["where"]]
    t.aside = sum(c[0] == "step" for c in me["calls"]) - on
    t.order += ["refused"] if isinstance(out, G.Refused) else ["whole"] + log.after
    return t
