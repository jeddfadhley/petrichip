"""Lane A: assembler round-trip, placement, linking and error checks."""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from petri import SPEC, TT4X2, BIG, Model, asm, row_fields, image_layout  # noqa: E402
from petri import config as C  # noqa: E402
from petri.asm import AsmError  # noqa: E402
from petri.model import decode_row  # noqa: E402

I2C_BIT = """
const Q = 125
pin SCL = 2 z
pin SDA = 3 z
pin SCLI = 10
chan D0 = 0 in SDA msb
counter n = 1 reload 8
place LO* SET RISE ERR
LO -> SET   when not ERR do SDA od D0
SET -> RISE after Q do SCL release
RISE -> LO  when SCL high after 2Q do SCL low, shift D0, dec n
"""

TWO_SENDERS = """
pin TX = 0 high
chan D0 = 0 in TX lsb
place BUS_FREE*
net A
counter n
place IDLE* DATA STOP
IDLE BUS_FREE -> DATA do load D0, TX low, reload n
DATA -> STOP when n == 0 after 7 do TX high
STOP -> IDLE BUS_FREE after 7
net B
counter n
place IDLE* DATA STOP
IDLE BUS_FREE -> DATA do load D0, TX low, reload n
DATA -> STOP when n == 0 after 7 do TX high
STOP -> IDLE BUS_FREE after 7
mutex {A.DATA A.STOP} {B.DATA B.STOP}
"""


@pytest.mark.parametrize("cfg", [SPEC, BIG])
@pytest.mark.parametrize("text", [I2C_BIT, TWO_SENDERS])
def test_round_trip(text, cfg):
    w = asm.assemble(text, cfg)
    d = asm.disassemble(w, cfg)
    assert asm.assemble(d, cfg) == w
    assert asm.disassemble(asm.assemble(d, cfg), cfg) == d


def test_round_trip_random_rows():
    rnd = random.Random(1)
    cfg = SPEC
    for _ in range(50):
        lines = ["place " + " ".join(f"q{i}" + ("*" if rnd.random() < .3 else "") for i in range(32)),
                 "pin X = 5 high", "pin Y = 12", "chan D = 1 in Y msb", "counter k = 3 reload 9"]
        for s in rnd.sample(range(cfg.rows), 10):
            ins = " ".join(f"q{i}" for i in rnd.sample(range(32), rnd.randint(1, 3)))
            outs = " ".join(f"q{i}" for i in rnd.sample(range(32), rnd.randint(0, 3))) or "-"
            g = rnd.sample([f"q{rnd.randrange(32)}", f"not q{rnd.randrange(32)}", "Y high",
                            "k == 0", "D bit0"], rnd.randint(0, 3))
            a = rnd.sample(["X toggle", "dec k", "shift D", "Y od D"], rnd.randint(0, 3))
            delay = rnd.randrange(1, 1000) if s < cfg.timed and rnd.random() < .7 else 0
            line = f"@{s} {ins} -> {outs}"
            if g: line += " when " + ", ".join(g)
            if delay: line += f" after {delay}"
            if a: line += " do " + ", ".join(a)
            lines.append(line)
        w = asm.assemble("\n".join(lines), cfg)
        assert asm.assemble(asm.disassemble(w, cfg), cfg) == w


def test_fields_encode():
    a = asm.assemble_full(I2C_BIT, SPEC)
    rows = {r.name: (s, r) for s, r in enumerate(a.rows) if r}
    s, r = rows["RISE -> LO"]
    assert s < SPEC.timed and r.delay == 250
    lay = image_layout(SPEC)
    W = SPEC.row_words
    d = decode_row(a.words[lay["ROWS"] + s * W: lay["ROWS"] + (s + 1) * W], SPEC, True)
    assert d.pguards == ((a.pins["SCL"], C.PG_HIGH),)
    assert d.ca == (1, C.CA_DEC) and d.da == C.DA_SHIFT and d.delay == 250
    s, _ = rows["LO -> SET"]
    assert s >= SPEC.timed                      # immediate
    assert a.words[lay["CHAN_CFG"]] == 0x10 | 3 and a.words[lay["RELOAD"] + 1] == 8


def test_linking_and_mutex():
    a = asm.assemble_full(TWO_SENDERS, SPEC)
    assert a.places[:4] == ["BUS_FREE", "A.IDLE", "A.DATA", "A.STOP"]
    assert a.counters == {"A.n": 0, "B.n": 1}
    assert a.mutexes == [[0b1100, 0b1100000]]
    # list-of-texts linking: same image as one text with net sections
    t1 = "pin P = 0\nnet a\nplace X* Y\nX -> Y"
    t2 = "net b\nplace X* Y\nX -> Y"
    assert asm.assemble([t1, t2], SPEC) == asm.assemble(t1 + "\n" + t2, SPEC)


def test_two_senders_priority_lower_row_wins():
    m = Model(SPEC)
    a = asm.assemble_full(TWO_SENDERS, SPEC)
    m.load(a.words)
    m.chans[0].tx += [1, 2]
    r = m.step()
    assert r.fired == 1 << SPEC.timed           # net A's start row (first immediate slot)
    assert m.marking >> 2 & 1 and not m.marking >> 6 & 1


def test_row_placement():
    a = asm.assemble_full("place X* Y Z\nX -> Y\nY -> Z after 3\n@40 Z -> X\nX -> Z after 1", SPEC)
    names = {r.name: s for s, r in enumerate(a.rows) if r}
    assert names == {"Y -> Z": 0, "X -> Z": 1, "X -> Y": 32, "Z -> X": 40}
    # all-timed 4x2: delay-0 rows fall back to timed slots
    a = asm.assemble_full("place X* Y\nX -> Y\nY -> X after 2", TT4X2)
    assert {r.name: s for s, r in enumerate(a.rows) if r} == {"Y -> X": 0, "X -> Y": 1}


def test_expressions():
    a = asm.assemble_full("const Q = 5\nconst B = (Q*4+3)/2\nplace X*\nX -> X after 2Q+B-1", SPEC)
    assert a.rows[0].delay == 10 + 11 - 1


@pytest.mark.parametrize("text,msg", [
    ("pin A = 9\nplace X*\nX -> X when A rise after 3", "edge guards"),
    ("place " + " ".join(f"p{i}" for i in range(33)), "over budget"),
    ("place X\n" + "\n".join("X -> X after 1" for _ in range(33)), "over budget"),
    ("chan D = 2", "over budget"),
    ("place X\nX -> Y", "unknown place"),
    ("pin A = 1\nchan D0 = 0\nchan D1 = 1\nplace X\nX -> X when D0 bit1 do shift D1", "one channel"),
    ("place X\nX -> X after 70000", "does not fit"),
    ("place X\n@40 X -> X after 2", "not a timed row"),
    ("pin A = 1\nplace X\nX -> X do A high, A low, A toggle", "more than 2"),
    ("counter n\nplace X\nX -> X when n == 1", "compare with 0"),
])
def test_errors(text, msg):
    with pytest.raises(AsmError, match=msg):
        asm.assemble(text, SPEC)


def test_image_writes_and_dot():
    a = asm.assemble_full(I2C_BIT, SPEC)
    w = a.writes()
    assert w[0] == (0x01, [0]) and w[1] == (0x18, [0]) and len(w[2][1]) == 48 * 9
    assert "digraph" in a.dot() and "p0 -> t" in a.dot()


def test_disassembled_text_is_readable():
    d = asm.disassemble(asm.assemble(I2C_BIT, SPEC), SPEC)
    assert "when P2 high after 250 do P2 low, dec c1, shift D0" in d
    assert "when not p3 do P3 od D0" in d
