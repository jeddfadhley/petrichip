"""Lane I: assembler fixes (constant names sharing a prefix, hex literals)
and the `home` / `terminal` statements used by pncheck."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from petri import SPEC, asm  # noqa: E402
from petri.asm import AsmError, eval_expr  # noqa: E402
from petri.pncheck import check_text  # noqa: E402


# ------------------------------------------------ constants sharing a prefix

def test_const_names_sharing_a_prefix():
    # regression: "T0H" was read as "T0*H" (unknown constant 'T0')
    a = asm.assemble_full("""
const T0 = 3
const T0H = 20
const T0L = T0H + 23
const H2 = 2T0
place A* B
A -> B after T0H
B -> A after T0L - T0
""", SPEC)
    assert [r.delay for r in a.rows[:2]] == [20, 40]


@pytest.mark.parametrize("src,want", [
    ("0x10", 16), ("0x1F + 1", 32), ("0b101", 5), ("2Q", 250), ("2Q+1", 251),
    ("Q2 + 1", 8), ("T0H - T0", 17), ("3*(Q-5)/4", 90), ("net1.B + 1", 435),
])
def test_eval_expr(src, want):
    env = {"Q": 125, "Q2": 7, "T0": 3, "T0H": 20, "net1.B": 434}
    assert eval_expr(src, env.__getitem__) == want


def test_local_const_with_digit_names():
    a = asm.assemble_full("""
net ws
const T1H = 40
const T1 = 1
place A* B
A -> B after T1H - T1
B -> A after T1H
""", SPEC)
    assert [r.delay for r in a.rows[:2]] == [39, 40]


# ------------------------------------------------------- home and terminal

ONESHOT = """
pin DQ = 3 z
place START* WAIT DONE PRESENT ABSENT
START -> WAIT do DQ low
WAIT -> DONE PRESENT when DQ low after 9
WAIT -> DONE ABSENT when DQ high after 9
terminal {DONE PRESENT} {DONE ABSENT}
"""


def test_terminal_parsed():
    a = asm.assemble_full(ONESHOT, SPEC)
    assert a.home is None
    assert [a.place_names(t) for t in a.terminals] == [["DONE", "PRESENT"], ["DONE", "ABSENT"]]


def test_terminal_makes_deadlock_pass():
    no_term = ONESHOT.replace("terminal", "# terminal")
    assert check_text(no_term).verdict("deadlock") == "FAIL"
    assert check_text(ONESHOT).verdict("deadlock") == "PASS"


LOOP = """
place A* B ERR
A -> B
B -> A
B -> ERR
ERR -> B
"""


def test_home_statement():
    a = asm.assemble_full(LOOP + "home {B}\n", SPEC)
    assert a.place_names(a.home) == ["B"]
    assert check_text(LOOP + "home {B}\n").verdict("home-state") == "PASS"
    sticky = LOOP.replace("ERR -> B\n", "")
    assert check_text(sticky).verdict("home-state") == "FAIL"
    assert check_text(sticky + "home {ERR}\n").verdict("home-state") == "PASS"


def test_home_terminal_local_names_and_empty_marking():
    a = asm.assemble_full("""
net x
place A* B
A -> B
B -> -
home {A}
terminal {}
""", SPEC)
    assert a.place_names(a.home) == ["x.A"]
    assert a.terminals == [0]


def test_check_text_keyword_overrides_statement():
    rep = check_text(ONESHOT, terminal=[])
    assert rep.verdict("deadlock") == "FAIL"


@pytest.mark.parametrize("bad,msg", [
    ("home {A} {B}", "one"),
    ("home {A}\nhome {B}", "twice"),
    ("home A", "{P Q"),
    ("terminal", "one or more"),
    ("terminal {NOPE}", "unknown place"),
])
def test_home_terminal_errors(bad, msg):
    with pytest.raises(AsmError, match=msg):
        asm.assemble_full("place A* B\nA -> B\n" + bad + "\n", SPEC)
