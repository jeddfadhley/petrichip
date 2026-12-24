"""The code in sw/petri/netfmt.md runs as printed, on the shipped chip, and
slips in a net give one clear line, never a traceback."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from petri import DEFAULT, asm
from petri.config import SPEC, row_fields
from petri.pncheck import check_text, main

GUIDE = open(os.path.join(os.path.dirname(__file__), "..", "petri", "netfmt.md"), encoding="utf-8").read()
NET = re.search(r"## 2\. .*?```\n(.*?)```", GUIDE, re.S)[1]
API = re.search(r"```python\n(.*?)```", GUIDE, re.S)[1]


def test_example_net_passes():
    rep = check_text(NET)
    assert rep.ok, rep.text()
    assert any(r.prop.startswith("mutex") for r in rep.results)


def test_api_example_runs():
    code = "\n".join(l for l in API.splitlines() if not l.startswith("m.trace"))
    env = {"text": NET, "pins_in": 0, "addr": 1, "value": 1}
    import petri.model
    env["petri"] = petri
    exec(code, env)
    assert env["cfg"] is DEFAULT
    assert asm.assemble(env["text2"], DEFAULT) == env["words"]


def test_bit_counts_in_the_text():
    for cfg, text in ((DEFAULT, "shipped chip has 122 bits"), (SPEC, "`SPEC`: 119 bits")):
        assert max(o + w for f, (o, w) in row_fields(cfg).items() if f != "DELAY") == int(re.search(r"\d+", text)[0])
        assert text in GUIDE and row_fields(cfg)["DELAY"][0] == 8 * 16 and cfg.row_words == 9


@pytest.mark.parametrize("old, new, line", [
    ("place IDLE* DATA", "place IDLE * DATA", 3),        # an empty name
    ("place IDLE* DATA", "place * DATA", 3),
    ("pin TX = 0", "pin TX 0", 4),
    ("after B-2", "after B-", 13),
    ("after B-2", "after (B", 13),
    ("STOP -> IDLE", "STOP > IDLE", 13),
    ("chan D0 = 0", "chan D0 =", 6),
    ("reload 8", "reload", 7),
])
def test_slip_gives_one_line(tmp_path, capsys, old, new, line):
    assert old in NET
    f = tmp_path / "slip.pn"
    f.write_text(NET.replace(old, new, 1), encoding="utf-8")
    assert main([str(f)]) == 2
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and f"line {line}: " in err
