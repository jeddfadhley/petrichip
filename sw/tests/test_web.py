"""Lane I: the browser viewer (web/) against the Python reference.

* web/samples/*.trace.json are up to date with sw/petri/model.py and nets/;
* `node web/check.js`: the JS port (pn.js + model.js) reproduces every
  sample trace clock for clock;
* pn.js assembles every nets/**.pn like asm.py: same places, initial
  marking, row in every slot, delays, pin/counter/channel registers,
  home and terminal; and rejects what asm.py rejects.
"""
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sw"))
from petri import BIG, SPEC, Config, asm  # noqa: E402
from petri.config import image_layout  # noqa: E402

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")
NETS = sorted((ROOT / "nets").rglob("*.pn"))
CFG4 = Config(channels=4, name="spec-4ch")


def js_symbols(path, cfg):
    out = subprocess.run([NODE, str(ROOT / "web" / "check.js"), "--symbols", str(path),
                          json.dumps(asdict(cfg))], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def fit(text):
    for cfg in (SPEC, CFG4, BIG):
        try:
            return cfg, asm.assemble_full(text, cfg)
        except asm.AsmError:
            continue
    return SPEC, None


def test_sample_traces_fresh():
    r = subprocess.run([sys.executable, str(ROOT / "web" / "samples" / "make_traces.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@needs_node
def test_js_model_matches_python_traces():
    r = subprocess.run([NODE, str(ROOT / "web" / "check.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("every field matches") >= 9


@needs_node
@pytest.mark.parametrize("path", NETS, ids=lambda p: str(p.relative_to(ROOT / "nets")))
def test_js_assembles_like_python(path):
    cfg, a = fit(path.read_text())
    js = js_symbols(path, cfg)
    if a is None:
        assert "error" in js
        return
    assert "error" not in js, js
    lay = image_layout(cfg)
    w = a.words
    assert js["places"] == [p for p in a.places if p is not None]
    assert js["init"] == [a.marking >> i & 1 for i in range(len(js["places"]))]
    for s, r in enumerate(a.rows):
        j = js["rows"][s]
        if r is None:
            assert j is None, (s, j)
            continue
        assert j["name"] == r.name and j["delay"] == r.delay, (s, j, r.name)
        assert sum(1 << p for p in j["in"]) == r.IN and sum(1 << p for p in j["out"]) == r.OUT
    assert js["pinOut"] == w[lay["PIN_OUT"]] and js["pinOe"] == w[lay["PIN_OE"]]
    assert js["reloads"] == w[lay["RELOAD"]:lay["RELOAD"] + cfg.counters]
    assert js["chanCfg"] == w[lay["CHAN_CFG"]:lay["CHAN_CFG"] + cfg.channels]
    mask = lambda ps: sum(1 << p for p in ps)  # noqa: E731
    assert (None if js["home"] is None else mask(js["home"])) == a.home
    assert [mask(t) for t in js["terminal"]] == a.terminals


BAD = [
    "place A*\nA -> B\n",                       # unknown place
    "place A* B\nA -> B after 2Q\n",            # unknown constant
    "const T0H = 3\nplace A* B\nA -> B after T0\n",
    "place A* B\npin P = 3\nA -> B when P rise after 4\n",
    "place A* B\nA -> B when A, B, A\n",
    "place A* B\nhome {A} {B}\n",
    "place A* B\nterminal\n",
    "bogus statement\n",
]


@needs_node
@pytest.mark.parametrize("text", BAD)
def test_js_rejects_what_python_rejects(text, tmp_path):
    with pytest.raises(asm.AsmError) as e:
        asm.assemble_full(text, SPEC)
    p = tmp_path / "bad.pn"
    p.write_text(text)
    js = js_symbols(p, SPEC)
    assert js.get("error") == str(e.value)


@needs_node
@pytest.mark.parametrize("text", [
    "const T0 = 3\nconst T0H = 20\nplace A* B\nA -> B after T0H - T0\nB -> A after 0x10\n",
    "net x\nconst Q = 5\nplace A* B C\n@40 A -> B when not C do -\nB -> A after 2Q + 1\nhome {A}\nterminal {} {C}\n",
])
def test_js_assembles_tricky_text(text, tmp_path):
    text = text.replace(" do -", "")
    p = tmp_path / "t.pn"
    p.write_text(text)
    a = asm.assemble_full(text, SPEC)
    js = js_symbols(p, SPEC)
    assert "error" not in js, js
    got = {s: (r["name"], r["delay"]) for s, r in enumerate(js["rows"]) if r}
    assert got == {s: (r.name, r.delay) for s, r in enumerate(a.rows) if r}
