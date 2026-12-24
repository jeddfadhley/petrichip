"""Shared helpers for the showcase demo nets (nets/demos/*.pn). No tests
here; the test_demos_*.py files import it."""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from petri import asm  # noqa: E402
from petri.pncheck import check_text  # noqa: E402

DEMOS = os.path.join(os.path.dirname(__file__), "..", "..", "nets", "demos")


def demo_text(name, **consts):
    """Text of nets/demos/NAME.pn with `const K = ...` lines replaced."""
    with open(os.path.join(DEMOS, name + ".pn")) as f:
        t = f.read()
    for k, v in consts.items():
        t, n = re.subn(rf"^const {k} = .*$", f"const {k} = {v}", t, flags=re.M)
        assert n == 1, k
    return t


SAFETY = ("1-safety", "pin-driver exclusion", "counter-action exclusion", "channel-action exclusion")


def pncheck(text, cfg, name, deadlock="PASS", home="PASS", mutex="PASS"):
    """Run pncheck; the search must be complete, safety must PASS, and the
    deadlock / home / every mutex verdict must be as given (None = skip)."""
    rep = check_text(text, cfg, name=name)
    assert rep.info["complete"], rep.text()
    for p in SAFETY:
        assert rep.verdict(p) == "PASS", rep.text()
    if deadlock:
        assert rep.verdict("deadlock") == deadlock, rep.text()
    if home:
        assert rep.verdict("home-state") == home, rep.text()
    mx = [r for r in rep.results if r.prop.startswith("mutex")]
    if mutex:
        assert mx and all(r.verdict == mutex for r in mx), rep.text()
    return rep


def size(text, cfg):
    """(places, rows, timed rows, counters, channels) used by a net."""
    a = asm.assemble_full(text, cfg)
    rows = [r for r in a.rows if r]
    return (sum(p is not None for p in a.places), len(rows),
            sum(1 for r in rows if r.delay), len(set(a.counters.values())),
            len(set(a.channels.values())))
