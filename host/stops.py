"""PC only: nets that stop on purpose.

Some nets keep a token in an error place until the host has seen it, and some
run once. pncheck rightly reports both: the net cannot get back to its start
(home-state reachability), or nothing can fire any more (deadlock freedom).
Such a net is accepted only if its author names the places where it stops, and
only if the stop is all that is wrong:

- nothing else fails: every other line is a PASS and the search is complete;
- each named place is one that no row empties, that the net starts without and
  that can get marked. Such a token stays for good, so every name is needed;
- pncheck runs again on the net plus one row per name, "the host clears it".
  Then every position must lead back to the start, or to no tokens at all, for
  a net that the host has to start again. All other lines must still be a PASS.

So a second dead end somewhere else is still a FAIL.
"""
import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sw"))
from petri import asm                                                   # noqa: E402
from petri.config import DEFAULT                                        # noqa: E402
from petri.pncheck import Checker, NetError, Row, from_image            # noqa: E402

HOME, DEAD = "home-state reachability", "deadlock freedom"


class Graph(Checker):
    """pncheck's search, with what it saw kept."""

    def _report(self, first, dead, waits, wait_example, complete, succs):
        self.dead, self.succs, self.complete = dead, succs, complete
        return super()._report(first, dead, waits, wait_example, complete, succs)

    def lost(self, *marks):
        """Positions from which no position with one of these markings can be reached."""
        back = [[] for _ in self.states]
        for a, to in self.succs:
            for b in to:
                back[b].append(a)
        good = {i for i, s in enumerate(self.states) if s[0] in marks}
        todo = deque(good)
        while todo:
            for a in back[todo.popleft()]:
                if a not in good:
                    good.add(a)
                    todo.append(a)
        return [i for i in range(len(self.states)) if i not in good]


def failed(report):
    """The lines that are not a PASS."""
    return {r.prop: r.verdict for r in report.results if r.verdict != "PASS"}


def search(text, clears=(), max_states=10**7):
    """(assembly, graph, pncheck's report), as check_text gives it. For each
    name in clears the net gets a row that stands for the host."""
    a = asm.assemble_full(text, DEFAULT)
    net = from_image(a.words, DEFAULT, symbols=a.symbols, mutex=a.mutexes,
                     home=None if a.home is None else a.place_names(a.home),
                     terminal=[a.place_names(t) for t in a.terminals])
    free = [i for i in range(DEFAULT.rows) if a.rows[i] is None]
    if len(free) < len(clears):
        raise NetError("no unused row left to stand for the host")
    for name in clears:
        net.rows.append(Row(name="host clears " + name, inp=(name,), index=free.pop()))
    g = Graph(net, sizes=DEFAULT, max_states=max_states)
    rep = g.run()
    rep.notes = list(a.notes)
    return a, g, rep


def enough(text, names, max_states):
    """None if clearing these places does not mend the net. Otherwise whether
    the host then has to put the start tokens back."""
    try:
        _, g, rep = search(text, names, max_states)
    except NetError:
        return None
    if not g.complete or set(failed(rep)) - {HOME, DEAD}:
        return None
    if any(g.states[d][0] not in g.cn.terminal | {0} for d in g.dead) or g.lost(g.cn.home, 0):
        return None
    return bool(g.lost(g.cn.home))


def stopping_places(text, found, max_states=10**7):
    """The names that allow() accepts for this net, [] if there are none.
    found is what search(text) gave."""
    a, g, rep = found
    if not failed(rep) or set(failed(rep).items()) - {(HOME, "FAIL"), (DEAD, "FAIL")}:
        return []
    names = a.place_names(marked(g) & ~g.cn.home & ~emptied(a))
    return names if names and enough(text, names, max_states) is not None else []


def marked(g):
    """Places that hold a token in some position."""
    mask = 0
    for s in g.states:
        mask |= s[0]
    return mask


def emptied(a):
    """Places that some row takes a token from without giving it back."""
    mask = 0
    for r in a.rows:
        mask |= r.IN & ~r.OUT if r else 0
    return mask


def allow(text, names, found, max_states=10**7):
    """(True, sentence for the image) if the named places are the whole story,
    else (False, why not). found is what search(text) gave."""
    a, g, rep = found
    bad = failed(rep)
    if not bad:
        return False, "Nothing to allow: every line is a PASS. Leave --allow-stop out."
    other = ["%s %s" % (v, p) for p, v in bad.items() if (p, v) not in ((HOME, "FAIL"), (DEAD, "FAIL"))]
    if other:
        return False, "Only a stop can be allowed by name, not: %s." % ", ".join(other)
    for n in names:
        if n not in a.places:
            return False, "There is no place %s." % n
        at = a.places.index(n)
        if emptied(a) >> at & 1:
            return False, "%s is not a place where the net stops: a row takes its token." % n
        if g.cn.home >> at & 1 or not marked(g) >> at & 1:
            return False, "%s does not stop this net. Leave it out." % n
    again = enough(text, names, max_states)
    if again is None:
        return False, "Clearing %s does not mend the net: it also stops somewhere else." % ", ".join(names)
    shown = []
    for n in names:
        at = [i for i in g.lost(g.cn.home) if g.states[i][0] >> a.places.index(n) & 1]
        # the plainest one: dead if there is one, and with little else going on
        i = min(at, key=lambda i: (i not in g.dead, bin(g.states[i][0] & ~g.cn.home).count("1"), i))
        if g.cn.fmt_marking(g.states[i][0]) not in shown:
            shown.append(g.cn.fmt_marking(g.states[i][0]))
    return True, ("ALLOWED BY NAME: FAIL %s. Once %s is marked, as in %s, the net cannot get back to its start: "
                  "the host has to clear %s%s. With that, pncheck finds nothing else wrong." % (
                      ", FAIL ".join(bad), " or ".join(names), " or ".join(shown),
                      "it" if len(names) == 1 else "them", " and put the start tokens back" if again else ""))
