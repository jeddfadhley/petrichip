"""Soundness cross-check: every (marking, counters) the lane A model reaches
under random pins and host FIFO pushes is in pncheck's reachable set, and
every fault the model raises is a pncheck FAIL."""

import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

model = pytest.importorskip("petri.model")
from petri import config as C  # noqa: E402
from petri.pncheck import Checker, from_image  # noqa: E402
from test_pncheck import _encode  # noqa: E402

CFG = C.Config(places=5, rows=6, timed=3, counters=2, channels=1, counter_bits=3, name="tiny")


def random_rows(rng):
    rows = {}
    for slot in range(CFG.rows):
        f = {"IN": rng.randrange(1, 1 << CFG.places) & rng.choice([1, 2, 4, 8, 16, 3, 6, 12]) or 1,
             "OUT": rng.choice([0, 1, 2, 4, 8, 16, 3, 5, 24])}
        if rng.random() < 0.3:
            f.update({"T0_IDX": rng.randrange(CFG.places), "T0_VALID": 1, "T0_POL": rng.randrange(2)})
        if rng.random() < 0.4:
            f.update({"PG0_PIN": rng.randrange(3), "PG0_MODE": rng.choice([1, 2, 3, 4])})
        if rng.random() < 0.4:
            f.update({"PA0_PIN": rng.randrange(2), "PA0_MODE": rng.randrange(1, 7)})
        if rng.random() < 0.15:
            f.update({"PA1_PIN": rng.randrange(2), "PA1_MODE": rng.randrange(1, 7)})
        if rng.random() < 0.4:
            f.update({"CG_CTR": rng.randrange(2), "CG_MODE": rng.choice([1, 2])})
        if rng.random() < 0.4:
            f.update({"CA_CTR": rng.randrange(2), "CA_MODE": rng.choice([1, 2])})
        if rng.random() < 0.3:
            f.update({"DG_MODE": rng.randrange(1, 4)})
        if rng.random() < 0.3:
            f.update({"DA_MODE": rng.randrange(1, 4)})
        if slot < CFG.timed and rng.random() < 0.5 and not (
                f.get("PG0_MODE") in (3, 4)):
            f["DELAY"] = rng.randrange(1, 4)
        rows[slot] = f
    return rows


@pytest.mark.parametrize("seed", list(range(40)) + [317])  # 317: bit1 vs TX-empty guard bug
def test_model_runs_inside_abstraction(seed):
    rng = random.Random(seed)
    rows = random_rows(rng)
    mark = rng.randrange(1, 1 << CFG.places)
    words = _encode(CFG, rows, mark, [rng.randrange(1, 4), rng.randrange(0, 3)])
    ck = Checker(from_image(words, CFG), sizes=CFG, max_states=10**5)
    rep = ck.run()
    assert rep.info["complete"]
    reach = set(ck.states)
    fifo = C.regmap(CFG)["CHAN"] + 1
    m = model.Model(CFG)
    m.load(words)
    for _ in range(400):
        if rng.random() < 0.1:
            m.reg_write(fifo, rng.randrange(256))
        r = m.step(rng.randrange(8))
        st = (r.marking, tuple(r.counters))
        assert st in reach, (seed, st)
        acts = [k for k in rows if r.fired >> k & 1 and rows[k].get("DA_MODE")]
        if len(acts) > 1:                  # two actions on the one channel
            assert rep.verdict("channel-action") == "FAIL", (seed, acts)
    if m.faults & C.F_OVERFLOW:
        assert rep.verdict("1-safety") == "FAIL"
    if m.faults & C.F_PINCLASH:
        assert rep.verdict("pin-driver") == "FAIL"
