"""nets/broken/ holds a net that is wrong on purpose. pncheck must reject it and
print the path to the clash. The library's version of the same idea must pass."""
from pathlib import Path

from petri.config import FEAT_SAFE
from petri.pncheck import check_text

NETS = Path(__file__).resolve().parents[2] / "nets"
BOTH_START = ("A: IDLE -> DATA", "B: IDLE -> DATA")


def results(rel):
    rep = check_text((NETS / rel).read_text(), FEAT_SAFE)
    assert rep.info["complete"]
    return {r.prop.split(" (")[0].split(" {")[0]: r for r in rep.results}


def test_two_senders_that_only_look_are_rejected():
    res = results("broken/inhibitor_two_senders.pn")
    for prop in ("pin-driver exclusion", "mutex"):
        assert res[prop].verdict == "FAIL"
        assert res[prop].firing_sequence == [BOTH_START]


def test_two_senders_that_take_a_token_pass():
    assert {r.verdict for r in results("two_senders.pn").values()} == {"PASS"}
