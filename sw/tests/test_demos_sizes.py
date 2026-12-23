"""The size table in nets/demos/README.md matches the assembler, and each
net fits the preset it names (and not a smaller one)."""

import os
import re

import pytest

from petri import BIG, SPEC, TT4X2, asm
from petri.asm import AsmError
from test_demos_util import DEMOS, demo_text, size

PRESETS = {"4x2": TT4X2, "SPEC": SPEC, "BIG": BIG}
ORDER = ["4x2", "SPEC", "BIG"]


def table():
    with open(os.path.join(DEMOS, "README.md")) as f:
        t = f.read()
    rows = re.findall(r"^\| `(\w+)\.pn`[^|]*\| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\w+) \|$",
                      t, flags=re.M)
    return {r[0]: (tuple(map(int, r[1:6])), r[6]) for r in rows}


def fits(text, cfg):
    try:
        asm.assemble(text, cfg)
        return True
    except (AsmError, AssertionError):
        return False


def test_table_lists_every_net():
    nets = {f[:-3] for f in os.listdir(DEMOS) if f.endswith(".pn")}
    assert set(table()) == nets


@pytest.mark.parametrize("name", sorted(table()))
def test_size_and_preset(name):
    (sz, preset) = table()[name]
    text = demo_text(name)
    assert size(text, PRESETS[preset]) == sz
    assert fits(text, PRESETS[preset])
    i = ORDER.index(preset)
    if i:
        assert not fits(text, PRESETS[ORDER[i - 1]]), "fits a smaller preset"
