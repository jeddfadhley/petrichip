"""`after long N` is exactly `after N`, or it is refused.

A plain wait starts again whenever one of its row's enabling conditions fails for a
clock. Model._enabled lists them all: IN places, test arcs, pin guards, counter guard,
data guard, a byte in the TX FIFO for `load`. It also starts again when the row is
due but a row in a lower slot has the token. `push` into a full FIFO is not a
condition: the byte is dropped and the row fires.

Found 24 Dec 2026 by the second checker: `after long N do load D` counted while the
FIFO was empty (N = 140,000 with a byte at clock 60,000 fired at 140,000, not 200,001).

* ALLOWED: each combination, for several N and *every* sequence of inputs. A
  breadth-first search runs the net with `after long` on a 2-bit delay field beside
  the plain net on a wide one, until no new pair of states turns up. Pins, enables,
  written places, faults, counters, channels must agree after every clock. The input
  synchroniser is left out: the search picks the synchronised level directly.
* REFUSED: everything else, with what to write instead.
"""
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from petri import Config, Model, PRESETS, asm  # noqa: E402
from petri.asm import AsmError  # noqa: E402

SAFE = PRESETS["feat-safe"]
SHORT = Config(places=16, rows=24, timed=12, counters=3, channels=2, fifo_depth=1, delay_bits=2,
               ctr_inc=True, lean=True, name="short")
HEAD = "pin P = 0\npin Q = 1\npin X = 2\npin Y = 3\nchan D = 0 in Q\ncounter u = 0 reload 2\n"
BACK = "B -> A when Q high\n"

# %s is the wait. Rows with @0 win ties against the waiting row, rows with @23 lose them.
ALLOWED = {
    "place": "place A* B\nA -> B after %s do X toggle\n" + BACK,
    "self loop": "place A*\nA -> A after %s do X toggle\n",
    "self loop, pin high": "place A*\nA -> A when P high after %s do X toggle\n",
    "pin high": "place A* B\nA -> B when P high after %s do X toggle\n" + BACK,
    "pin low": "place A* B\nA -> B when P low after %s do X toggle\n" + BACK,
    "two pins": "place A* B\nA -> B when P high, Q low after %s do X toggle\nB -> A\n",
    "read arc": "place A* B C* E\nA -> B when C after %s do X toggle\nB -> A\nC -> E when P high\nE -> C when Q high\n",
    "not place": "place A* B C* E\nA -> B when not C after %s do X toggle\nB -> A\nC -> E when P high\nE -> C when Q high\n",
    "two IN places": "place A* B C* E\nA C -> B after %s do X toggle\nB -> A C\nC -> E when P high\nE -> C when Q high\n",
    "pin and not place": "place A* B C* E\nA -> B when not C, Q high after %s do X toggle\nB -> A\nC -> E when P high\nE -> C when P low\n",
    "taken, winner": "place A* B C\n@0 A -> C when P high\nA -> B after %s do X toggle\nC -> A when Q high\n" + BACK,
    "taken, loser": "place A* B C\n@23 A -> C when P high\nA -> B after %s do X toggle\nC -> A when Q high\n" + BACK,
    "taken and returned, winner": "place A* B\n@0 A -> A when P high do Y toggle\nA -> B after %s do X toggle\n" + BACK,
    "taken and returned, loser": "place A* B\n@23 A -> A when P high do Y toggle\nA -> B after %s do X toggle\n" + BACK,
    "taken and returned, pin": "place A* B\n@0 A -> A when P high\nA -> B when Q low after %s do X toggle\nB -> A\n",
    "taken, put back by a third row": "place A* B C D*\n@0 A -> C when P high\n@1 D -> A when P high\n"
                                      "A -> B after %s do X toggle\nC -> D when Q high\nB -> A\n",
    "blocked by a row that is blocked": "place A* B C* E\n@0 C -> C when P high\n@1 A C -> E when P high\n"
                                        "A -> B after %s do X toggle\nB -> A\nE -> A C when Q high\n",
    "timed rival": "place A* B C\n@0 A -> C when Q low after 3 do Y toggle\nA -> B when P high after %s do X toggle\nC -> A\nB -> A\n",
    "timed rival returns": "place A* B\n@0 A -> A after 3 do Y toggle\nA -> B when P high after %s do X toggle\nB -> A\n",
    "two long waits, one token": "place A* B C\nA -> C when P high after %s do Y toggle\nA -> B when Q high after %s do X toggle\nB -> A\nC -> A\n",
    "push, RX full": "place A* B\nA -> B when P high after %s do push D, X toggle\nB -> A do shift D\n",
    "shift and data pin": "place A* B\nA -> B when P high after %s do shift D, X data D\nB -> A\n",
    "own counter": "place A* B\nA -> B when P high after %s do inc u, X toggle\nB -> A when u != 0 do dec u\nB -> A when u == 0\n",
    "then": "place A* B\nA -> B when P high after %s do X toggle then Y toggle\n" + BACK,
    "then load": "place A* B\nA -> B when P high after %s do X toggle then load D, Y toggle\nB -> A do shift D\n",
}
TX = {"then load"}                  # a host byte can arrive on any clock


def pair(text, n, short, wide):
    k = text.count("%s")
    a = asm.assemble_full(HEAD + text % ((f"long {n}",) * k), short)
    b = asm.assemble_full(HEAD + text % ((str(n),) * k), wide)
    assert any(r and r.helper for r in a.rows)
    for r in b.rows:                # the written rows sit in the same slots
        if r: assert r.helper or a.rows[r.slot].line == r.line
    places = sum(p is not None and "~" not in p for p in a.places)
    return a, b, (1 << places) - 1


def key(m):
    return (m.marking, tuple(m.ages), tuple(m.counters), m.pin_out, m.pin_oe, m.faults,
            tuple((c.sr, tuple(c.tx), tuple(c.rx), c.overrun) for c in m.chans))


def put(m, k):
    m.marking, ages, ctrs, m.pin_out, m.pin_oe, m.faults, chans = k
    m.ages, m.counters = list(ages), list(ctrs)
    for c, (sr, tx, rx, over) in zip(m.chans, chans):
        c.sr, c.tx, c.rx, c.overrun = sr, list(tx), list(rx), over


def then_bits(asmb):
    """`x~then` places, which both nets have, at different indexes."""
    return [i for i, p in enumerate(asmb.places) if p and "~then" in p]


def seen(m, mask, then):
    return (m.marking & mask, [m.marking >> i & 1 for i in then], m.pin_out, m.pin_oe, m.faults, m.counters[0],
            [(c.sr, c.tx, c.rx, c.overrun) for c in m.chans])


def search(text, n, tx=False, limit=400000):
    """All input sequences. Returns (pairs of states, clocks on which the long row fired)."""
    a, b, mask = pair(text, n, SHORT, replace(SHORT, delay_bits=8, name="wide"))
    ma, mb = Model(SHORT).load(a.words), Model(replace(SHORT, delay_bits=8, name="wide")).load(b.words)
    ta, tb = then_bits(a), then_bits(b)
    row = next(1 << r.slot for r in a.rows if r and not r.helper and "after long" in r.text)
    todo = [(key(ma), key(mb))]
    done, fires = set(todo), 0
    while todo:
        s = todo.pop()
        for x in range(8 if tx else 4):
            put(ma, s[0]); put(mb, s[1])
            for m in (ma, mb):
                m.s2 = m.s3 = x & 3
                if x & 4 and not m.chans[0].tx: m.chans[0].tx.append(1)
            fires += bool(ma.step(0).fired & row)
            mb.step(0)
            assert seen(ma, mask, ta) == seen(mb, mask, tb), (n, x, s)
            t = (key(ma), key(mb))
            if t not in done:
                assert len(done) < limit
                done.add(t); todo.append(t)
    return len(done), fires


@pytest.mark.parametrize("name", ALLOWED)
def test_every_input_sequence(name):
    total = 0
    for n in (4, 5, 7, 8, 9, 13) if name != "two long waits, one token" else (4, 7):
        states, fires = search(ALLOWED[name], n, name in TX)
        assert fires, "the waiting row never fired"
        total += states
    print(f"{name}: {total} pairs of states")


def test_the_search_notices_a_missing_helper():
    """Without its `again` or `cancel` rows the loop is wrong, and the search says so."""
    real = asm._Asm.expand_long
    for what, name in (("again", "taken and returned, winner"), ("again", "blocked by a row that is blocked"),
                       ("cancel", "pin high"), ("cancel", "taken, winner")):
        asm._Asm.expand_long = lambda *a, what=what: [r for r in real(*a) if what not in r.name]
        try:
            with pytest.raises(AssertionError):
                for n in (7, 8, 9): search(ALLOWED[name], n)
        finally:
            asm._Asm.expand_long = real


@pytest.mark.parametrize("n,at", [(100, 60), (140, 60)])
def test_the_case_that_was_wrong(n, at):
    """The same shape as the finding: what the plain row does, and that long refuses it."""
    text = "pin X = 0\nchan D = 0\nplace A* B\nA -> B after %s do load D, X toggle\nB -> B\n"
    m = Model(SAFE).load(asm.assemble(text % n, SAFE))
    for t in range(400):
        if t == at: m.reg_write(asm.regmap(SAFE)["CHAN"] + 1, 0x55)
        if m.step(0).pins_out & 1: break
    assert t == at + 1 + n
    with pytest.raises(AsmError, match="byte to load arrives; use two rows"):
        asm.assemble(text % f"long {n * 1000}", SAFE)


REFUSED = {
    "A -> B after long %d do load D": "byte to load arrives; use two rows",
    "A -> B after long %d do load D then X high": "byte to load arrives; use two rows",
    "A -> B when u == 0 after long %d": "counter guard; use two rows",
    "A -> B when u != 0 after long %d": "counter guard; use two rows",
    "A -> B when D bit1 after long %d": "data guard changes; use two rows",
    "A -> B when D bit0 after long %d": "data guard changes; use two rows",
    "A -> B when D empty after long %d": "data guard changes; use two rows",
    "A -> B when P rise after long %d": "edge guards require delay 0",
    "A -> B when P fall after long %d": "edge guards require delay 0",
    "A C -> B when E after long %d": "watch 2 places",
    "A -> B when C, not E after long %d": "watch 2 places",
    "A C E -> B after long %d": "watch 2 places",
    "- -> B after long %d": "needs an IN place",
}


@pytest.mark.parametrize("row", REFUSED)
def test_what_it_cannot_do_exactly_is_refused(row):
    with pytest.raises(AsmError, match=REFUSED[row]):
        asm.assemble_full(HEAD + "place A* B C E\n" + row % 70000, SAFE)
    if "rise" not in row and "fall" not in row:         # the short wait stays an ordinary row
        asm.assemble_full(HEAD + "place A* B C E\n" + row % 65535, SAFE)
