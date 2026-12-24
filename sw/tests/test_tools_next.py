"""Inputs that used to make asm.py or pncheck.py give a wrong answer without
saying so, and the two text expansions `after long` and `do .. then ..`.

Four false PASSes, all fixed on 24 Dec 2026. In each the checker printed PASS
for a property the net breaks. No net in nets/ was affected: images and
verdicts are the same before and after.

1. Repeated name. `mutex {X.Q X.Q} {Y.V}` checked the place after X.Q, because
   the assembler added the bit of X.Q twice.
   Found: reported with the line number when this work was handed over, and
   reproduced here. Test: test_place_sets_refuse_what_they_would_misread.
2. Part of a mutex ignored. An unclosed group or a name outside the braces was
   dropped, and an empty group `{}` can never be marked, so the line passed.
   Found: by reading asm.py for more faults of kind 1. Same test.
3. Counter called C1. `counter C1 reload 3` at index 0 lost its reload value to
   the made-up name of the unused counter 1, so an overflow was missed.
   Found: by the bug hunt (the checker against the model)
   and separately by reading from_image(). Test: test_counter_named_like_another_index.
4. Hidden row. A form feed or U+2028 inside a comment ended the comment, so the
   text after it ran as a row that an editor shows as part of the comment.
   Found: by the second checker, written from a draft manual alone (checker2/found).
   Tests: test_hidden_rows_are_refused, test_every_other_line_end_is_refused.
"""
import random
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from petri import Model, PRESETS, SPEC, asm  # noqa: E402
from petri import config as C  # noqa: E402
from petri.asm import AsmError, assemble_full  # noqa: E402
from petri.pncheck import Net, NetError, Row, check, check_text, from_image, main  # noqa: E402

CFG = PRESETS["feat-safe"]

# X.Q and Y.V are marked together from the start; the places after them never are.
BOTH = "net X\nplace Q* R\nnet Y\nplace V* W\nnet\nX.Q -> X.Q\nY.V -> Y.V\n"


# ------------------------------------------------------- place sets {..}

@pytest.mark.parametrize("line,msg", [
    ("mutex {X.Q X.Q} {Y.V}", "named twice"),       # was the bit of X.R: PASS
    ("mutex {X.R} {Y.W} {X.Q Y.V", "markings are written"),   # unclosed group was dropped
    ("mutex X.Q {X.R} {Y.V}", "markings are written"),        # stray name was dropped
    ("mutex {X.Q} {}", "empty"),                    # an empty group is never marked
    ("home {X.Q X.Q}", "named twice"),
    ("terminal {X.Q X.Q}", "named twice"),
])
def test_place_sets_refuse_what_they_would_misread(line, msg):
    with pytest.raises(AsmError, match=msg):
        assemble_full(BOTH + line, CFG)


def test_repeat_found_through_local_and_global_name():
    with pytest.raises(AsmError, match="named twice"):
        assemble_full("net X\nplace Q* R\nQ -> Q\nmutex {Q X.Q} {R}", CFG)


def test_correct_mutex_on_that_net_fails():
    assert check_text(BOTH + "mutex {X.Q X.R} {Y.V}", CFG).verdict("mutex") == "FAIL"


def test_verdict_is_the_worst_of_several_mutexes():
    rep = check_text(BOTH + "mutex {X.Q} {X.R}\nmutex {X.Q} {Y.V}", CFG)
    assert [r.verdict for r in rep.results if r.prop.startswith("mutex")] == ["PASS", "FAIL"]
    assert rep.verdict("mutex") == "FAIL"


def test_net_api_refuses_empty_mutex_group():
    with pytest.raises(NetError, match="empty group"):
        check(Net(["A"], [Row("a", ("A",), ("A",))], ["A"], mutex=[[["A"], []]]))


# ------------------------------------- user names against made-up names

CLASH = """place A* B C D*
counter %s reload 3
A -> B do reload %s
B -> D when %s != 0
B -> C when %s == 0
C -> A
"""


@pytest.mark.parametrize("name", ["n", "C0", "C1", "C7"])
def test_counter_named_like_another_index(name):
    # D already holds a token, so B -> D overflows; it needs the reload value 3
    text = CLASH.replace("%s", name)
    m = Model(CFG).load(asm.assemble(text, CFG))
    assert any(m.step(0).faults & C.F_OVERFLOW for _ in range(10))
    assert check_text(text, CFG).verdict("1-safety") == "FAIL"


def test_place_named_like_another_index():
    assert check_text("place p1* p2\np1 -> p2\np2 -> p1\n", CFG).ok


def test_labels_stay_one_per_index():
    a = assemble_full("place p1* p0 q\npin pin3 = 5\npin pin5 = 3\nchan D1 = 0\nchan x = 1\n"
                      "counter C1\ncounter C2\n"
                      "p1 -> p0 do load D1, pin3 high, reload C1\np0 -> q do load x, pin5 high, dec C2\n", CFG)
    net = from_image(a.words, CFG, symbols=a.symbols)
    assert net.places[:3] == ["p1", "p0", "q"]
    assert len(set(net.places)) == CFG.places and len(net.counters) == CFG.counters
    r0, r1 = net.rows
    assert (r0.data_action[0], r1.data_action[0]) == ("D1", "x")
    assert (r0.pin_actions[0][0], r1.pin_actions[0][0]) == ("pin3", "pin5")
    assert (r0.counter_action[0], r1.counter_action[0]) == ("C1", "C2")


# ------------------------------------------------- checker, other inputs

def test_capped_steps_are_not_a_proof():
    net = Net(["A", "B"], [Row("a", ("A",), ("A",), pin_actions=(("X", "high"),)),
                           Row("b", ("B",), ("B",), pin_actions=(("X", "low"),))], ["A", "B"])
    assert check(net).verdict("pin-driver") == "FAIL"
    assert check(net, max_step_rows=1).verdict("pin-driver") == "INCOMPLETE"
    assert check(net, max_step_rows=2).verdict("pin-driver") == "FAIL"
    one = Net(["A"], [Row("a", ("A",), ("A",))], ["A"])
    assert check(one, max_step_rows=1).ok       # the cap left nothing out


def test_image_of_another_preset_is_refused():
    words = asm.assemble("place A* B*\nA -> B\n", SPEC)
    for f in (from_image, asm.disassemble, asm.image_writes):
        with pytest.raises(AsmError, match="another preset"):
            f(words, CFG)


def test_command_line(tmp_path, capsys):
    f = tmp_path / "n.pn"
    f.write_text("place A* B\ncounter n = 7\nA -> B do inc n\nB -> A do dec n\n")
    assert main([str(f)]) == 0                  # INC and counter 7: the shipped sizes
    assert "preset feat-safe: 32 places, 40 rows" in capsys.readouterr().out
    assert main([str(f), "--preset", "spec"]) == 2      # no INC, 4 counters
    assert "not checked" in capsys.readouterr().err
    assert main([str(tmp_path / "none.pn")]) == 2
    f.write_text("place A* B*\nA -> B\n")
    assert main([str(f)]) == 1


def test_blank_out_side_is_reported():
    text = "place A* B\npin X = 0\nA -> do X high\n"
    assert "nothing after '->', so the token is removed" in check_text(text, CFG).text()
    assert asm.assemble(text, CFG) == asm.assemble(text.replace("-> do", "-> - do"), CFG)


def test_row_without_in_place_is_reported():
    assert "never fires" in check_text("place A* B\nA -> A\n- -> B\n", CFG).text()


# ----------------------------------------------- assembler: last one won

@pytest.mark.parametrize("text,msg", [
    ("const B = 100\nconst B = 7", "declared twice"),
    ("const B = 5\nnet x\ncounter n reload B\nconst B = 9", "already used"),
    ("pin TX = 1\npin TX = 2", "declared twice"),
    ("pin X = 1 high\npin Y = 1 low", "two start levels"),
    ("pin R = 5\nchan D0 = 0 in R msb\nchan E = 0", "different options"),
    ("chan D0 = 0\nchan D0 = 1", "declared twice"),
    ("pin A = 1\npin B = 2\nchan D0 = 0 in A in B", "one 'in PIN'"),
    ("chan D0 = 0 lsb msb", "one of lsb"),
    ("counter a reload 5\ncounter b = 0", "already taken by a"),
    ("counter a = 0 reload 5\ncounter b = 0 reload 9", "two reload"),
    ("counter a = 1\ncounter a = 2", "declared twice"),
    ("counter a\ncounter a", "declared twice"),
    ("place IDLE * DATA", "bad place name"),
    ("place A* do\nA -> do", "bad place name"),
    ("place A* B\npin X = 1\nA -> B when do X high", "nothing after 'when'"),
    ("place A* B\nA -> B after 100/2Q\nconst Q = 5", "ambiguous"),
    ("place A* B\nA -> B after 5/0", "bad expression"),
    ("place A* B\nA -> B after True", "unknown constant"),       # was 1
    ("place A* B\nA -> B after 007", "bad expression"),
    ("place A* B\u0663\nA -> A", "plain ASCII"),
    ("place A* B # a comment\nA\x07-> B", "plain ASCII"),
    ("counter a = 0 reload 5\ncounter b = 0", "two reload"),
])
def test_quiet_misreadings_are_errors(text, msg):
    with pytest.raises(AsmError, match=msg):
        assemble_full(text, CFG)


# The two nets the second checker found (checker2/found/next_hidden_row_*.pn, 24 Dec):
# an editor shows the row as part of the comment, and the assembler ran it.
HIDDEN = {
    "formfeed": "place A* B\nA -> B # was \x0cA -> -\nB -> A\n",
    "u2028": "place A* B\nB -> A # was \u2028A -> B\n",
}
LINE_ENDS = [c for c in map(chr, range(0x110000)) if len(("a" + c + "b").splitlines()) == 2 and c != "\n"]


@pytest.mark.parametrize("name", HIDDEN)
def test_hidden_rows_are_refused(name, tmp_path, capsys):
    with pytest.raises(AsmError, match="line 2: a hidden line break, character U.(000C|2028)"):
        assemble_full(HIDDEN[name], CFG)
    f = tmp_path / "h.pn"
    f.write_bytes(HIDDEN[name].encode())
    assert main([str(f)]) == 2 and "hidden line break" in capsys.readouterr().err


def test_every_other_line_end_is_refused(tmp_path):
    assert len(LINE_ENDS) == 9 and set(LINE_ENDS) == set(asm.LINE_ENDS)
    for c in LINE_ENDS:
        with pytest.raises(AsmError, match=f"line 1: a hidden line break, character U.{ord(c):04X}"):
            assemble_full(f"place A* B # was {c}A -> B\nB -> A\n", CFG)
    f = tmp_path / "cr.pn"                      # open() would turn a lone CR into a line end
    f.write_bytes(b"place A* B # was \rA -> B\nB -> A\n")
    assert main([str(f)]) == 2


def test_ordinary_line_ends_and_comments():
    a = assemble_full("place A* B # caf\u00e9\r\nA -> B\r\nB -> A\n", CFG)
    assert [r.line for r in a.rows if r] == [2, 3]


def test_terminal_with_a_repeat_hid_a_deadlock():
    # {A A} was {B}, so the dead end in B counted as intended
    net = "place A* B\nA -> B\n"
    assert check_text(net + "terminal {A}\n", CFG).verdict("deadlock") == "FAIL"
    with pytest.raises(AsmError, match="named twice"):
        assemble_full(net + "terminal {A A}\n", CFG)


def test_place_called_p1_at_another_index():
    a = assemble_full("place x p1* p0\nx -> p1\np1 -> p0\np0 -> p1\n", CFG)
    net = from_image(a.words, CFG, symbols=a.symbols)
    assert net.places[:3] == ["x", "p1", "p0"] and list(net.initial) == ["p1"]
    assert check_text("place x p1* p0\nx -> p1\np1 -> p0\np0 -> p1\n", CFG).ok


@pytest.mark.parametrize("word", sorted(asm.RESERVED))
def test_words_of_the_language_are_not_names(word):
    for decl in (f"place A* {word}", f"pin {word} = 1", f"chan {word} = 0", f"counter {word}",
                 f"const {word} = 5", f"net {word}"):
        with pytest.raises(AsmError, match="a word of the language"):
            assemble_full(decl, CFG)


@pytest.mark.parametrize("row,msg", [
    ("A -> B when C and", "empty item"),
    ("A -> B when C,, A", "empty item"),
    ("A -> B do X high,", "empty item"),
    ("A -> B do X high, then X low", "empty item"),
    ("A -> B after 3/0", "bad expression"),
    ("A - -> B", "stands alone"),
    ("A A -> B", "named twice on one side"),        # not two tokens: a place holds one
    ("A -> B B", "named twice on one side"),
    ("net a b", "one name"),
])
def test_rows_a_reader_could_misread(row, msg):
    with pytest.raises(AsmError, match=msg):
        assemble_full("pin X = 0\nplace A* B C\n" + row, CFG)


def test_same_declaration_twice_is_fine():
    head = "const B = 9\npin TX = 1 high\npin RX = 2\nchan D0 = 0 in RX msb\ncounter n = 3 reload 4\n"
    a = assemble_full([head, head + "place A*\nA -> A after B do TX low, load D0, reload n"], CFG)
    assert a.words == asm.assemble(head + "place A*\nA -> A after B do TX low, load D0, reload n", CFG)


def test_disassemble_refuses_never_guard():
    w = asm.assemble("place A* B\ncounter n\nA -> B when n != 0\n", CFG)
    off, _ = CFG.fields["CG_MODE"]
    w[CFG.timed * CFG.row_words + off // 16] |= 3 << off % 16
    with pytest.raises(AsmError, match="never true"):
        asm.disassemble(w, CFG)


# ------------------------------------------------------------ after long  (see also test_after_long.py)

def fire_clocks(text, cfg, pin, clocks, pins=lambda t: 0):
    """Clocks at which the output level of a pin changes."""
    m = Model(cfg).load(asm.assemble(text, cfg))
    out, last = [], m.pin_out >> pin & 1
    for t in range(clocks):
        v = m.step(pins(t)).pins_out >> pin & 1
        if v != last:
            out.append(t)
        last = v
    return out


def test_after_long_every_length_with_a_short_delay_field():
    small, loop = replace(CFG, delay_bits=4), "pin X = 0\nplace A*\nA -> A after %s do X toggle\n"
    for n in list(range(1, 200)) + [1000, 3000, 4078, 4079, 4095]:
        got = fire_clocks(loop % f"long {n}", small, 0, 2 * n + 3)
        assert got == [n, 2 * n + 1], n
    with pytest.raises(AsmError, match="too long for one counter .at most 4095"):
        assemble_full(loop % "long 4096", small)


@pytest.mark.parametrize("n", [65535, 65536, 65537, 131072, 200000])
def test_after_long_real_sizes(n):
    text = f"pin X = 0\nplace A* B\nA -> B after long {n} do X toggle\nB -> B\n"
    assert fire_clocks(text, CFG, 0, n + 5) == [n]


@pytest.mark.parametrize("n", [65536, 65537, 255 * 65536, 255 * 65536 + 1, 255 * 65536 + 2, 256 * 65536 - 1])
def test_after_long_near_the_limit(n):
    """Too long to run here: check the sum the loop is built on."""
    a = assemble_full(f"place A* B\nA -> B after long {n}\nB -> B\n", CFG)
    last, tick = a.rows[0], a.rows[1]
    count = a.words[C.image_layout(CFG)["RELOAD"]]
    assert 1 <= last.delay <= 65534 and 1 <= count <= 255
    assert 2 + count * (tick.delay + 1) + last.delay == n + 1
    with pytest.raises(AsmError, match="at most 16777215"):
        assemble_full("place A* B\nA -> B after long 16777216\n", CFG)


def test_after_long_short_wait_is_an_ordinary_row():
    t = "const ms = 50\nplace A* B\nA -> B after %s\n"
    assert asm.assemble(t % "long 2ms", CFG) == asm.assemble(t % "2ms", CFG)


def test_after_long_as_time_out_checks_clean():
    text = """const ms = 50000
pin RX = 1
pin OK = 2
place IDLE* WAIT DEAD
IDLE -> WAIT
WAIT -> IDLE when RX low do OK toggle
WAIT -> DEAD after long 20ms
home {WAIT}
terminal {DEAD}
"""
    rep = check_text(text, CFG)
    for p in ("1-safety", "pin-driver", "counter", "channel", "deadlock"):
        assert rep.verdict(p) == "PASS", rep.text()
    assert "uses counter 0, 2 places and 5 rows (3 timed)" in rep.text()
    assert check_text(text.replace("terminal {DEAD}", ""), CFG).verdict("deadlock") == "FAIL"


def test_after_long_keeps_declared_indexes_and_user_counters():
    a = assemble_full("place A* B\nplace C\ncounter n = 0 reload 7\nA -> B after long 100000 do reload n\n"
                      "net z\nplace Q\n", CFG)
    assert a.places[:4] == ["A", "B", "C", "z.Q"]
    assert a.counters["n"] == 0 and a.counters["A~n1"] == 1


@pytest.mark.parametrize("row,msg", [
    ("A -> B when n == 0 after long 70000", "counter guard"),
    ("A -> B when D bit1 after long 70000", "data guard"),
    ("A -> B when X rise after long 70000", "edge guards"),
    ("- -> B after long 70000", "needs an IN place"),
    ("A -> B after 70000", "does not fit 16 bits .a longer wait: after long N"),
    ("A -> B after long 0-1", "does not fit"),
])
def test_after_long_refusals(row, msg):
    with pytest.raises(AsmError, match=msg):
        assemble_full("place A* B E\npin X = 1\nchan D = 0 in X\ncounter n\n" + row, CFG)


def random_net(rng):
    """Two or three one-token machines that watch each other and two input pins.
    Some rows return their token, and some are pinned to a slot."""
    pinned = rng.sample([0, 1, 2, 5, 8, 30, 38, 39], 8)
    L = ["pin I0 = 0", "pin I1 = 1"]
    nets = [[f"{c}{i}" for i in range(rng.randint(2, 3))] for c in "ABC"[:rng.randint(2, 3)]]
    for ps in nets:
        L.append(f"place {ps[0]}* " + " ".join(ps[1:]))
    out = 2
    for k, ps in enumerate(nets):
        others = [p for q in nets if q is not ps for p in q]
        for p in ps:
            for _ in range(rng.randint(1, 2)):
                if out < 16: L.append(f"pin O{out} = {out}")
                g = [f"I{i} {rng.choice(['high', 'low'])}" for i in (0, 1) if rng.random() < .3]
                if rng.random() < .4:
                    g.append(rng.choice(["", "not "]) + rng.choice(others))
                n = rng.choice([0, 1, 3, 9]) if rng.random() < .4 else -rng.randint(16, 90)
                dst = rng.choice(ps)
                at = f"@{pinned.pop()} " if pinned and n in (0, 1, 3, 9) and rng.random() < .3 else ""
                if n and at and int(at[1:]) >= 24: at = ""
                L.append(at + f"{p} -> {dst}" + (" when " + ", ".join(g) if g else "")
                         + (f" after LONG{-n}" if n < 0 else f" after {n}") + (f" do O{out} toggle" if out < 16 else ""))
                out += 1
    return "\n".join(L)


def test_after_long_equals_plain_after_on_random_nets():
    small, wide = (replace(CFG, places=64, rows=72, timed=48, delay_bits=b, name=f"d{b}",
                           bridge=False, fault_capture=False, breakpoint=False, ctr_inc=False)
                   for b in (4, 16))
    done = fired = 0
    for seed in range(100):
        rng = random.Random(seed)
        text = random_net(rng)
        try:
            a = assemble_full(text.replace("LONG", "long "), small)
        except AsmError as e:
            assert "over budget" in str(e), e       # more than 8 long waits
            continue
        b = assemble_full(text.replace("LONG", ""), wide)
        mask = (1 << sum(n is not None for n in b.places)) - 1
        ma, mb = Model(small).load(a.words), Model(wide).load(b.words)
        pins, last = 0, 0
        for t in range(1500):
            if rng.random() < .02: pins ^= rng.choice([1, 2])
            x, y = ma.step(pins), mb.step(pins)
            assert (x.pins_out, x.marking & mask, x.faults) == (y.pins_out, y.marking, 0), (seed, t, text)
            fired += y.pins_out != last
            last = y.pins_out
        done += 1
    assert done > 60 and fired > 1500, (done, fired)


def test_helpers_do_not_change_who_wins_a_tie():
    """17 undelayed rows fill the 16 immediate slots. Helper rows used to go
    in source order and pushed `C -> E` into a timed slot, above `C -> D`.
    Found 24 Dec by random nets on the RTL (test_tools_next_rtl.py)."""
    text = ("pin GO = 0\nplace A* B C* D E P*\nA -> B after %s\n" + "C -> D when GO high\n" + "P -> P\n" * 14
            + "C -> E when GO high\n")
    def end(t):
        m = Model(CFG).load(asm.assemble(t, CFG))
        for _ in range(6): r = m.step(1)
        return r.marking & 0x3F
    assert end(text % "long 100000") == end(text % "50000")
    ranks = [[r.line for r in assemble_full(text % d, CFG).rows if r and not r.helper] for d in ("long 100000", "50000")]
    assert ranks[0] == ranks[1]


# ---------------------------------------------------------- do .. then ..

PINS = "".join(f"pin P{i} = {i} low\n" for i in range(6))


def test_then_equals_the_chain_written_by_hand():
    sugar = PINS + "place A* B\nA -> B after 5 do P0 high, P1 high then P2 high, P3 high then P4 high\nB -> A after 3 do P0 low\n"
    hand = PINS + ("place A* B H1 H2\nA -> H1 after 5 do P0 high, P1 high\nH1 -> H2 do P2 high, P3 high\n"
                   "H2 -> B do P4 high\nB -> A after 3 do P0 low\n")
    assert asm.assemble(sugar, CFG) == asm.assemble(hand, CFG)
    assert check_text(sugar, CFG).ok


def test_then_steps_are_one_clock_apart():
    m = Model(CFG).load(asm.assemble(PINS + "place A* B\nA -> B after 5 do P0 high, P1 high then P2 high, P3 high\n", CFG))
    assert [m.step(0).pins_out for _ in range(8)] == [0] * 5 + [3, 15, 15]


def test_then_keeps_each_step_to_one_channel_only():
    a = assemble_full("pin X = 0\npin Y = 1\nchan D0 = 0\nchan D1 = 1\nplace A* B\n"
                      "A -> B do X data D0, shift D0 then Y data D1, shift D1\n", CFG)
    assert [r.chan for r in a.rows if r] == [0, 1]


def test_then_does_not_open_a_hole_in_a_mutex():
    # A's token is in neither A.IDLE nor A.DATA for one clock while it drives the pin
    net = (PINS + "net A\nplace IDLE* DATA\nIDLE -> DATA do P0 high then P1 high\nDATA -> IDLE do P0 low then P1 low\n"
           "net B\nplace OFF ON*\nOFF -> ON\nON -> OFF\nnet\n")
    a = assemble_full(net + "mutex {A.DATA} {B.ON}\nmutex {A.IDLE} {A.DATA}\n", CFG)
    names = [[a.place_names(g) for g in groups] for groups in a.mutexes]
    assert names[0] == [["A.DATA", "A.IDLE~then", "A.DATA~then"], ["B.ON"]]
    assert names[1] == [["A.IDLE", "A.DATA~then"], ["A.DATA", "A.IDLE~then"]]
    assert check_text(net + "mutex {A.IDLE} {A.DATA}\n", CFG).verdict("mutex") == "PASS"


def test_then_and_after_long_together():
    text = PINS + "place A* B\nA -> B after long 70000 do P0 high, P1 high then P2 high\nB -> B\n"
    assert fire_clocks(text, CFG, 0, 70005) == [70000]
    assert fire_clocks(text, CFG, 2, 70005) == [70001]


@pytest.mark.parametrize("do,msg", [
    ("P0 high then", "both sides"),
    ("P0 high, P1 high, P2 high", "more than 2 pin actions"),
    ("P0 high then P1 high, P2 high, P3 high", "more than 2 pin actions"),
])
def test_then_refusals(do, msg):
    with pytest.raises(AsmError, match=msg):
        assemble_full(PINS + f"place A* B\nA -> B do {do}\n", CFG)
