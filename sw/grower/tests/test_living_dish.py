"""The living dish page shows what the grower did: fresh data, a clock-for-clock run, and controls that must fail."""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DISH = os.path.join(ROOT, "demos", "living-dish")
sys.path[:0] = [os.path.join(ROOT, "sw"), DISH]
import make_data as M  # noqa: E402
from grower import grow as G  # noqa: E402

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def load():
    return json.loads(open(os.path.join(DISH, "data.js")).read().split("window.LIVING = ", 1)[1].rstrip(";\n"))


def check(path=None):
    return subprocess.run(["node", os.path.join(DISH, "check.js")] + ([path] if path else []), capture_output=True, text=True)


def test_data_is_what_the_grower_says_now():
    """Built again from a fresh run, byte for byte."""
    assert open(os.path.join(DISH, "data.js")).read() == M.data()


def test_net_is_the_growers_normal_output():
    """grow.grow() called directly, with no watcher, gives the net on the page."""
    for d, (key, _, sig, _) in zip(load(), M.SHOW):
        if d["ok"]:
            assert G.grow(M.recordings(sig)).net.text == d["pn"], key
        else:
            with pytest.raises(G.Refused) as e:
                G.grow(M.recordings(sig))
            assert str(e.value) == d["why"]


@needs_node
def test_page_check():
    r = check()
    assert r.returncode == 0, r.stdout


def one_clock_late(d):
    d["run"]["model"][1][1] += 1
    d["run"]["model"][2][1] -= 1


def wrong_wait(d):
    d["pn"] = d["pn"].replace("after 28", "after 27")


def edited_recording(d):
    d["recordings"][3]["wire"][5][1] += 1
    d["recordings"][3]["wire"][6][1] -= 1


def swapped_growth(d):
    d["grow"][3], d["grow"][4] = d["grow"][4], d["grow"][3]


def invented_step(d):
    d["order"].insert(4, "fork")


def fold_elsewhere(d):
    d["folds"][-1]["moved"]["8"] = 7


def bytes_at_once(d):
    for w in d["run"]["host"][:-1]:
        w[0] = -185


@needs_node
@pytest.mark.parametrize("spoil", [bytes_at_once, one_clock_late, wrong_wait, edited_recording, swapped_growth, invented_step, fold_elsewhere], ids=lambda f: f.__name__)
def test_control_corrupt_data_fails(spoil, tmp_path):
    ds = load()
    before = json.dumps(ds)
    spoil(ds[0])
    assert json.dumps(ds) != before
    p = tmp_path / "data.js"
    p.write_text("window.LIVING = " + json.dumps(ds) + ";\n")
    r = check(str(p))
    assert r.returncode == 1 and "FAIL" in r.stdout, r.stdout + r.stderr
