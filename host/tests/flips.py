"""How many wrong row bits does the load self-test catch? Every stored bit of
every row is flipped, one at a time, in the reference model, and the library
runs its self-test on each wrong chip.

    PYTHONPATH=sw nice -n 10 python3 host/tests/flips.py uart_tx spi_ctrl ...

Not counted as wrong: flips that cannot change what the row does (selftest.meaning),
such as an output place of an unused row. Inputs are at rest: pins 0-7 pulled
up, the others at the level the net waits at. `inputs moved` repeats the test
with each input the net looks at held at its other level, and adds up the
catches."""
import collections
import json
import sys
import time

from common import DEFAULT, ModelTransport, asm
import make_image
import selftest
from petri import config as C
from petrichip import Chip, PetriError


class Quick(ModelTransport):
    """ModelTransport that jumps over the clocks at which nothing happens."""

    def __init__(self, world, **kw):
        def pins(out, oe):
            return out & oe & 0xFF | ~oe & world & 0xFF | world & 0xFF00
        super().__init__(pins, **kw)

    def run(self, clocks):
        selftest.glide(self.m, clocks, lambda: self.pins(self.m.pin_out, self.m.pin_oe))
        self.clocks += clocks

    def ticks_ms(self):
        """Only the wait for a net to stop asks. A wait ends within 1.3 ms or
        never, so give it 1 ms for each 50 ms on this clock."""
        self.run(50000)
        self.asked = getattr(self, "asked", 0) + 50
        return self.asked


def loaded(words, world, tests, **kw):
    """A chip on the model, loaded with words, and a function that runs the
    self-test on it: True if it passes."""
    c = Chip(Quick(world, **kw))
    c.load(words)
    tail = words[DEFAULT.rows * DEFAULT.row_words:]

    def passes(which):
        try:
            c._self_test(tail, [tests["quiet"], tests["pins"]], which)
            return True
        except PetriError as e:
            assert str(e).startswith("self-test failed"), e
            return False
    return c, passes


def kind(rows, i, bit, wrong):
    """Why a flip can stay unseen, for the table."""
    r, f = rows[i], selftest.field_of(DEFAULT, bit)
    if not r.IN:
        return "stray token place on an unused row"
    if any(m > C.PG_LOW for _, m in r.pguards):
        return "row that waits for an edge"
    if any(selftest.SPI_PINS >> p & 1 for p, _ in r.pguards):
        return "row that looks at a pin the host's SPI uses"
    if f == "DELAY":
        return "length of a wait"
    return {"PG": "pin guard", "CG": "counter guard", "DG": "data guard", "PA": "pin action", "CA": "counter action",
            "DA": "data action", "T0": "test arc", "T1": "test arc"}.get(f[:2], "place of a used row")


def measure(name, others=True):
    text = make_image.net(name)
    words = asm.assemble(text)
    maker = selftest.Maker(words)
    tests, hidden = selftest.make(words)
    wrong = [(i, b, r) for i, b, r in selftest.flips(words) if r is not None]
    inputs = sorted({p for r in maker.rows for p, m in r.pguards if p >= 8 and not selftest.SPI_PINS >> p & 1})
    out, caught = {}, {}
    runs = [("quiet", "quiet", maker.world), ("pins", "pins", maker.world)]
    if others:
        runs += [("other", "pins", maker.world ^ 1 << p) for p in inputs]
    for label, which, world in runs:
        c, passes = loaded(words, world, tests)
        assert passes(which), (name, label, "a good load must pass")
        got = caught.setdefault(label, set())
        for i, b, _ in wrong:
            if label == "other" and (i, b) in caught["pins"] | got:
                continue
            good = c.spi.m.row_words[i]
            c.spi.m.set_row(i, [w ^ (1 << b % 16 if k == b // 16 else 0) for k, w in enumerate(good)])
            if not passes(which):
                got.add((i, b))
            c.spi.m.set_row(i, good)
        assert passes(which)
    used = {(i, b) for i, b, _ in wrong if maker.rows[i].IN}
    out["net"], out["bits"], out["wrong"], out["used"] = name, len(selftest.flips(words)), len(wrong), len(used)
    for label in ("quiet", "pins"):
        out[label], out[label + "_used"] = len(caught[label]), len(caught[label] & used)
        out[label + "_expected"] = len(wrong) - len(hidden[label])
    moved = caught["pins"] | caught.get("other", set())
    out["moved"], out["moved_used"] = len(moved), len(moved & used)
    out["unseen"] = dict(collections.Counter(kind(maker.rows, i, b, r) for i, b, r in wrong
                                             if (i, b) not in moved).most_common())
    out["ms"] = [load_ms(words, maker.world, tests, w) for w in (None, "quiet", "pins")]
    return out


def load_ms(words, world, tests, which, clocks_per_bit=200):
    """Time on the wire at the board's default 250 kHz, without Python's own."""
    image = make_image.seal(0, "x", words, tests)
    t = Quick(world, clocks_per_bit=clocks_per_bit)
    before = t.clocks
    Chip(t).load(image, test=which)
    return round((t.clocks - before) / 50000, 1)


def main(names):
    for n in names:
        t = time.time()
        r = measure(n)
        r["seconds"] = round(time.time() - t)
        print(json.dumps(r), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] or ["uart_tx"])
