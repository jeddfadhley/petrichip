"""web/js/pn.js against asm.py on broken and odd texts: the same accept or
reject, the same line and wording in the error, and for accepted texts the
same image, names, mutex / home / terminal sets and notes.

The texts are library nets and the snippets below with one to three random
edits. PETRI_MUTANTS=N sets how many (default 3000)."""
import json
import os
import random
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sw"))
from petri import PRESETS, asm  # noqa: E402

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node not installed")

SAFE = PRESETS["feat-safe"]
CFGS = [SAFE, PRESETS["spec"], PRESETS["big"], replace(SAFE, delay_bits=4, name="d4")]

SNIPPETS = ["""const ms = 50
const Q = 0x10
pin X = 1 high
pin Y = 2
pin Z = 3
chan D0 = 0 in Y msb bridge
chan D1 = 1
counter n = 1 reload 2Q+1
place FREE*
net a
const T0H = 3*(Q-1)/4
place IDLE* DATA STOP
counter k reload 9
IDLE -> DATA when Y low, not b.RUN after long 1310ms do X low then load D0, Y high, Z low, reload k then X toggle
DATA -> DATA when k != 0 and Y high after T0H do X data D0, shift D0, dec k
@2 DATA -> STOP when k == 0 after 65535 do X od D0
STOP -> IDLE when D0 bit1 do push D0
mutex {IDLE} {DATA STOP}
net b
place RUN W*
W -> RUN when Y rise do inc n
RUN -> W after long 65536 do dec n then load D1
home {W a.IDLE FREE}
terminal {W} {RUN FREE}
net
mutex {a.DATA a.STOP} {b.RUN}
""", """pin A = 0
pin B = 1
place P* Q R
P -> Q when A high, B low after long 77777 do A high, B high then A low
Q -> R when not P after long 100000
Q -> P when D empty
chan D = 0 in A lsb
R -> - after 7
""", "place A* B\ncounter C1 reload 3\ncounter C2 = 5 reload 200/3\nA -> B do reload C1\nB -> A when C1 == 0 after 2*(3+4)//5 do dec C2\n"]

WORDS = """const place pin chan counter mutex home terminal net when after do and not then long -> - @0 @3 @30 @39 @99
{ } {} {A} , * = == != 0 1 2 3 7 9 15 16 255 256 65535 65536 70000 16777216 16777217 0x1F 0b11 010 00 2Q 5/2Q -1 - + / // ( )
high low rise fall toggle release data od bit1 bit0 empty reload dec inc load shift push z z1 in lsb msb bridge
A B X Q n IDLE DATA IDLE* * A** a.IDLE b. constructor toString __proto__ True 1_0 0x1_0 A~then # \t \x0b \u00e9 \u0663 \u2028 \r""".split(" ")
WORDS = [w for x in WORDS for w in (x.split("\n") if "\n" in x else [x])] + ["\t", "\x0b", "\u00a0", "# \u00e9", "\r", "\x1c", "# \x0c", "# \x85", "# \u2029", "# \x1e", "and", ",", "- A"]


def mutate(rng, text, other):
    lines = text.split("\n")
    for _ in range(rng.choice([1, 1, 1, 1, 2, 3])):
        i = rng.randrange(len(lines))
        kind = rng.randrange(14)
        t = re.findall(r"\s+|[\w.*]+|->|[=!]=|.", lines[i])
        if kind == 0: del lines[i]; lines = lines or [""]
        elif kind == 1: lines.insert(rng.randrange(len(lines) + 1), lines[i])
        elif kind == 2: lines.insert(i, rng.choice(other))
        elif kind == 3:
            j = rng.randrange(len(lines)); lines[i], lines[j] = lines[j], lines[i]
        elif kind >= 10:        # a different number: often still a valid net
            lines[i] = re.sub(r"\b[0-9]+\b", lambda m: str(max(0, int(m[0]) + rng.choice([-1, 1, 2, 70000]))), lines[i], count=1)
        elif t:
            j = rng.randrange(len(t))
            if kind == 4: del t[j]
            elif kind == 5: t.insert(j, t[j] + rng.choice(["", " "]))
            elif kind == 6: t.insert(j, " " + rng.choice(WORDS) + " ")
            elif kind == 7: t[j] = rng.choice(WORDS)
            elif kind == 8: t[j] = rng.choice(re.findall(r"[\w.*]+|->", text) or ["A"])
            else:
                k = rng.randrange(len(t)); t[j], t[k] = t[k], t[j]
            lines[i] = "".join(t)
    return "\n".join(lines)


def texts(n, seed=int(os.environ.get("PETRI_SEED", 1))):
    base = [p.read_text() for p in sorted((ROOT / "nets").rglob("*.pn"))] + SNIPPETS * 12
    rng = random.Random(seed)
    pool = [ln for t in base for ln in t.split("\n") if ln.strip()]
    out = [(t, c) for t in base[:-11 * len(SNIPPETS)] for c in range(len(CFGS))]
    while len(out) < n:
        t = rng.choice(base)
        out.append((mutate(rng, t, pool), rng.choice([0, 0, 0, 0, 2, 2, 2, 1, 3])))
    return out


def python(text, cfg):
    try:
        a = asm.assemble_full(text, cfg)
    except asm.AsmError as e:
        return {"error": str(e)}
    bits = lambda m: [i for i in range(cfg.places) if m >> i & 1]  # noqa: E731
    return {"image": a.words, "places": [p for p in a.places if p is not None],
            "rows": [r.name if r else None for r in a.rows],
            "mutex": [[bits(g) for g in m] for m in a.mutexes], "home": None if a.home is None else bits(a.home),
            "terminal": [bits(t) for t in a.terminals], "notes": a.notes,
            "pins": a.pins, "chans": a.channels, "counters": a.counters}


def javascript(jobs, tmp_path):
    f = tmp_path / "jobs.json"
    f.write_text(json.dumps({"cfgs": [asdict(c) for c in CFGS], "jobs": jobs}))
    out = tmp_path / "out"
    subprocess.run([NODE, str(ROOT / "web" / "check.js"), "--batch", str(f), str(out)], check=True)
    return [json.loads(x) for x in out.read_text().split("\n") if x]


def plain(e):
    """Python quotes a name with either quote mark and escapes it; JS doesn't."""
    return re.sub(r"['\"\\]", "", e.replace("\\t", "\t"))


def test_js_refuses_the_same_line_ends_and_names(tmp_path):
    ends = [c for c in map(chr, range(0x3000)) if len(("a" + c + "b").splitlines()) == 2 and c != "\n"]
    t = [f"place A* B # was {c}A -> B\nB -> A\n" for c in ends]
    t += [d % w for w in sorted(asm.RESERVED) for d in ("place A* %s", "pin %s = 1", "chan %s = 0", "counter %s", "const %s = 5", "net %s")]
    js = javascript([(x, 0) for x in t], tmp_path)
    assert len(ends) == 9
    for x, j in zip(t, js):
        assert plain(python(x, SAFE)["error"]) == plain(j["error"]), x


def test_js_agrees_with_python_on_mutated_texts(tmp_path):
    jobs = texts(int(os.environ.get("PETRI_MUTANTS", 3000)))
    js = javascript(jobs, tmp_path)
    assert len(js) == len(jobs)
    n, why, wording = Counter(), Counter(), []
    for (text, c), j in zip(jobs, js):
        p = python(text, CFGS[c])
        assert "crash" not in j, (text, j)
        assert ("error" in p) == ("error" in j), (CFGS[c].name, p.get("error"), j.get("error"), text)
        if "error" in p:
            n["rejected"] += 1
            why[re.sub(r"\d+|'[^']*'", "", p["error"])[:40]] += 1
            if plain(p["error"]) != plain(j["error"]): wording.append((p["error"], j["error"], text))
        else:
            n["accepted"] += 1
            n["long or then"] += any("[" in (r or "") for r in p["rows"])
            assert p == j, (CFGS[c].name, {k: (p[k], j[k]) for k in p if p[k] != j[k]}, text)
    print(dict(n), len(why), "kinds of error;", len(wording), "worded differently", wording[:3])
    assert not wording, wording[0]
    assert n["accepted"] > .2 * len(jobs) and n["rejected"] > .2 * len(jobs) and n["long or then"] > 50
